import logging
from collections import defaultdict
from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ContextTypes,
    filters,
)
from apscheduler.schedulers.asyncio import AsyncIOScheduler
 
from config import Config
from database import Database
from tracker import TrackingService
from handlers import BotHandlers
 
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
    handlers=[
        logging.FileHandler("bot.log"),
        logging.StreamHandler(),
    ],
)
logger = logging.getLogger(__name__)
 
 
async def check_updates(app: Application, db: Database, tracker: TrackingService):
    logger.info("Verificando atualizações de encomendas...")
 
    packages = await db.get_all_active_packages()
 
    # Agrupa atualizações por usuário: {user_id: [msg, msg, ...]}
    updates_by_user = defaultdict(list)
 
    for package in packages:
        try:
            result = await tracker.track(package["code"], package["carrier"])
 
            if result.get("error") or not result["events"]:
                continue
 
            last_event = result["events"][0]
 
            # Só notifica se o status mudou
            if last_event["description"] == package["last_status"]:
                continue
 
            await db.update_package_status(
                package["id"],
                last_event["description"],
                result.get("status", "in_transit"),
            )
 
            label  = package["name"] or package["code"]
            date   = last_event.get("date", "")[:16].replace("T", " ")
            loc    = last_event.get("location", "")
            status = result.get("status", "")
 
            entry = (
                f"📦 *{label}* (`{package['code']}`)\n"
                f"📍 {last_event['description']}"
            )
            if loc:
                entry += f"\n🏙 {loc}"
            if date:
                entry += f"\n🕐 {date}"
            if status == "delivered":
                entry += "\n✅ *Entregue!*"
 
            updates_by_user[package["user_id"]].append(entry)
 
        except Exception as e:
            logger.error(f"Erro ao verificar {package['code']}: {e}")
 
    # Envia uma mensagem por usuário com todas as atualizações agrupadas
    for user_id, entries in updates_by_user.items():
        try:
            if len(entries) == 1:
                msg = f"🔔 *Atualização de encomenda*\n\n{entries[0]}"
            else:
                joined = "\n\n".join(entries)
                msg    = f"🔔 *{len(entries)} atualizações de encomendas*\n\n{joined}"
 
            await app.bot.send_message(
                chat_id=user_id,
                text=msg,
                parse_mode="Markdown",
            )
        except Exception as e:
            logger.warning(f"Não foi possível notificar usuário {user_id}: {e}")
 
    total = sum(len(e) for e in updates_by_user.values())
    logger.info(f"Verificação concluída. {len(packages)} encomendas verificadas, {total} atualizações enviadas.")
 
 
def main():
    config = Config.load()
 
    async def post_init(application: Application):
        db      = Database(config.db_path)
        await db.init()
 
        tracker  = TrackingService(config)
        handlers = BotHandlers(db, tracker)
 
        # Registra os handlers
        application.add_handler(CommandHandler("start",   handlers.start))
        application.add_handler(CommandHandler("help",    handlers.help_cmd))
        application.add_handler(CommandHandler("status",  handlers.status_cmd))
        application.add_handler(CommandHandler("rastrear", handlers.track_cmd))
        application.add_handler(CommandHandler("minhas",  handlers.my_packages))
        application.add_handler(CommandHandler("remover", handlers.remove_package))
        application.add_handler(CommandHandler("limpar",  handlers.clear_packages))
        application.add_handler(CallbackQueryHandler(handlers.button_callback))
        application.add_handler(
            MessageHandler(filters.TEXT & ~filters.COMMAND, handlers.handle_text)
        )
 
        scheduler = AsyncIOScheduler()
        scheduler.add_job(
            check_updates,
            "interval",
            minutes=config.check_interval_minutes,
            args=[application, db, tracker],
            id="check_updates",
        )
        scheduler.start()
        logger.info("Bot iniciado! Pressione Ctrl+C para parar.")
 
    app = (
        Application.builder()
        .token(config.telegram_token)
        .post_init(post_init)
        .build()
    )
 
    app.run_polling(drop_pending_updates=True)
 
 
if __name__ == "__main__":
    main()