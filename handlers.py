import logging
from datetime import datetime
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes
from telegram.constants import ParseMode

from database import Database
from tracker import TrackingService, STATUS_EMOJI, ERROR_MESSAGES

logger = logging.getLogger(__name__)

MAX_PACKAGES_PER_USER = 20


class BotHandlers:
    def __init__(self, db: Database, tracker: TrackingService):
        self.db = db
        self.tracker = tracker

    async def start(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        name = update.effective_user.first_name
        text = (
            f"👋 Olá, *{name}*! Sou seu bot de rastreamento de encomendas.\n\n"
            "📦 Suporto *Correios, Amazon, AliExpress, Shopee, DHL, FedEx, UPS* e mais de 2000 transportadoras.\n\n"
            "🚀 *Como usar:*\n"
            "• Envie o *código de rastreamento* diretamente\n"
            "• Use `/rastrear CÓDIGO` para rastrear\n"
            "• Use `/rastrear CÓDIGO Nome` para salvar com apelido\n"
            "• Use `/minhas` para ver suas encomendas salvas\n\n"
            "🔔 *Notificações automáticas* a cada 30 minutos!\n\n"
            "Use /help para ver todos os comandos."
        )
        await update.message.reply_text(text, parse_mode=ParseMode.MARKDOWN)

    async def help_cmd(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        text = (
            "📖 *Comandos disponíveis:*\n\n"
            "`/rastrear CÓDIGO` — Rastreia e salva uma encomenda\n"
            "`/rastrear CÓDIGO Nome` — Salva com apelido (ex: /rastrear AA123 Tênis)\n"
            "`/minhas` — Lista suas encomendas salvas\n"
            "`/remover CÓDIGO` — Remove uma encomenda\n"
            "`/limpar` — Remove todas as encomendas\n"
            "`/status` — Verifica se as APIs estão funcionando\n\n"
            "💡 *Dica:* Você também pode enviar o código direto na conversa!\n\n"
            "📦 *Transportadoras suportadas:*\n"
            "Correios 🇧🇷, Amazon, AliExpress, Shopee, DHL, FedEx, UPS, JADLOG, Total Express e +2000 outras."
        )
        await update.message.reply_text(text, parse_mode=ParseMode.MARKDOWN)

    async def status_cmd(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        msg = await update.message.reply_text("🔄 Verificando APIs...")

        apis = await self.tracker.check_apis()

        def fmt(s: str) -> str:
            return {
                "ok": "✅ Online",
                "error": "❌ Com problemas",
                "timeout": "⏱ Timeout",
                "not_configured": "⚙️ Não configurada",
            }.get(s, "❓ Desconhecido")

        now = datetime.now().strftime("%d/%m/%Y %H:%M")
        lines = [
            "🛰 *Status das APIs*\n",
            f"📬 *Correios* (SeuRastreio): {fmt(apis.get('seurastreio', 'error'))}",
            f"🌍 *17track* (demais transportadoras): {fmt(apis.get('17track', 'error'))}",
            f"\n🕐 Verificado em: {now}",
        ]

        await msg.edit_text("\n".join(lines), parse_mode=ParseMode.MARKDOWN)

    async def track_cmd(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        if not ctx.args:
            await update.message.reply_text(
                "❌ Informe o código!\nExemplo: `/rastrear AA123456789BR`",
                parse_mode=ParseMode.MARKDOWN,
            )
            return

        code = ctx.args[0].upper().strip()
        name = " ".join(ctx.args[1:]) if len(ctx.args) > 1 else None
        user_id = update.effective_user.id

        await self._do_track(update, user_id, code, name)

    async def handle_text(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        text = update.message.text.strip()
        user_id = update.effective_user.id

        if len(text) >= 8 and " " not in text:
            await self._do_track(update, user_id, text.upper(), None)
        else:
            await update.message.reply_text(
                "🤔 Não entendi. Envie um *código de rastreamento* ou use /help.",
                parse_mode=ParseMode.MARKDOWN,
            )

    async def _do_track(self, update, user_id, code, name):
        count = await self.db.count_user_packages(user_id)
        if count >= MAX_PACKAGES_PER_USER:
            await update.message.reply_text(
                f"⚠️ Você atingiu o limite de *{MAX_PACKAGES_PER_USER} encomendas*.\n"
                "Use `/remover CÓDIGO` para liberar espaço.",
                parse_mode=ParseMode.MARKDOWN,
            )
            return

        msg = await update.message.reply_text("🔍 Rastreando... aguarde um momento.")
        result = await self.tracker.track(code)

        formatted = self.tracker.format_result(result, name)

        if not result.get("error"):
            existing = await self.db.get_package(user_id, code)
            if not existing:
                await self.db.add_package(user_id, code, name, result.get("carrier"))
                if result["events"]:
                    pkg = await self.db.get_package(user_id, code)
                    if pkg:
                        await self.db.update_package_status(
                            pkg["id"],
                            result["events"][0]["description"],
                            result.get("status", "pending"),
                        )

        keyboard = InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton(
                        "🔄 Atualizar", callback_data=f"refresh:{code}"
                    ),
                    InlineKeyboardButton("🗑 Remover", callback_data=f"remove:{code}"),
                ]
            ]
        )

        await msg.edit_text(
            formatted, parse_mode=ParseMode.MARKDOWN, reply_markup=keyboard
        )

    async def my_packages(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        user_id = update.effective_user.id
        packages = await self.db.get_user_packages(user_id)

        if not packages:
            await update.message.reply_text(
                "📭 Você não tem encomendas salvas.\n"
                "Use `/rastrear CÓDIGO` para adicionar uma!",
                parse_mode=ParseMode.MARKDOWN,
            )
            return

        lines = [f"📦 *Suas encomendas ({len(packages)}):*\n"]
        buttons = []

        for pkg in packages:
            status = pkg.get("status", "unknown")
            emoji = STATUS_EMOJI.get(status, "❓")
            label = pkg.get("name") or pkg["code"]
            last = pkg.get("last_status") or "_Sem atualização_"

            lines.append(
                f"{emoji} *{label}*\n" f"   `{pkg['code']}`\n" f"   ↳ {last}\n"
            )
            buttons.append(
                [
                    InlineKeyboardButton(
                        f"🔍 {label[:20]}", callback_data=f"refresh:{pkg['code']}"
                    ),
                    InlineKeyboardButton("🗑", callback_data=f"remove:{pkg['code']}"),
                ]
            )

        keyboard = InlineKeyboardMarkup(buttons)
        await update.message.reply_text(
            "\n".join(lines),
            parse_mode=ParseMode.MARKDOWN,
            reply_markup=keyboard,
        )

    async def remove_package(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        if not ctx.args:
            await update.message.reply_text(
                "❌ Informe o código!\nExemplo: `/remover AA123456789BR`",
                parse_mode=ParseMode.MARKDOWN,
            )
            return

        code = ctx.args[0].upper().strip()
        user_id = update.effective_user.id
        removed = await self.db.remove_package(user_id, code)

        if removed:
            await update.message.reply_text(
                f"✅ Encomenda `{code}` removida.", parse_mode=ParseMode.MARKDOWN
            )
        else:
            await update.message.reply_text(
                f"❌ Encomenda `{code}` não encontrada.", parse_mode=ParseMode.MARKDOWN
            )

    async def clear_packages(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        keyboard = InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton(
                        "✅ Sim, limpar tudo", callback_data="clear:confirm"
                    ),
                    InlineKeyboardButton("❌ Cancelar", callback_data="clear:cancel"),
                ]
            ]
        )
        await update.message.reply_text(
            "⚠️ Tem certeza que quer remover *todas* as suas encomendas?",
            parse_mode=ParseMode.MARKDOWN,
            reply_markup=keyboard,
        )

    async def button_callback(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        query = update.callback_query
        user_id = query.from_user.id
        data = query.data

        await query.answer()

        if data.startswith("refresh:"):
            code = data.split(":", 1)[1]
            await query.edit_message_text("🔍 Atualizando...")
            result = await self.tracker.track(code)

            if not result.get("error") and result["events"]:
                pkg = await self.db.get_package(user_id, code)
                if pkg:
                    await self.db.update_package_status(
                        pkg["id"],
                        result["events"][0]["description"],
                        result.get("status", "in_transit"),
                    )

            pkg = await self.db.get_package(user_id, code)
            name = pkg.get("name") if pkg else None
            formatted = self.tracker.format_result(result, name)
            keyboard = InlineKeyboardMarkup(
                [
                    [
                        InlineKeyboardButton(
                            "🔄 Atualizar", callback_data=f"refresh:{code}"
                        ),
                        InlineKeyboardButton(
                            "🗑 Remover", callback_data=f"remove:{code}"
                        ),
                    ]
                ]
            )
            await query.edit_message_text(
                formatted, parse_mode=ParseMode.MARKDOWN, reply_markup=keyboard
            )

        elif data.startswith("remove:"):
            code = data.split(":", 1)[1]
            removed = await self.db.remove_package(user_id, code)
            if removed:
                await query.edit_message_text(
                    f"✅ Encomenda `{code}` removida.", parse_mode=ParseMode.MARKDOWN
                )
            else:
                await query.edit_message_text(
                    f"❌ Encomenda `{code}` não encontrada.",
                    parse_mode=ParseMode.MARKDOWN,
                )

        elif data == "clear:confirm":
            n = await self.db.clear_user_packages(user_id)
            await query.edit_message_text(
                f"✅ *{n} encomenda(s)* removida(s).", parse_mode=ParseMode.MARKDOWN
            )

        elif data == "clear:cancel":
            await query.edit_message_text("❌ Operação cancelada.")
