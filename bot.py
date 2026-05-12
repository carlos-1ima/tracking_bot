import logging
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
    # Verifica atualizações e notifica usuários
    logger.info("Verificando atualizações de encomendas...")

    packages = await db.get_all_active_packages()

    for package in packages:
        try:
            result = await tracker.track(package["code"], package["carrier"])
            if not result:
                continue

            last_event = result["events"][0] if result["events"] else None
            if not last_event:
                continue

            # Só notifica se o status mudou
            if last_event["description"] != package["last_status"]:
                await db.update_package_status(
                    package["id"],
                    last_event["description"],
                    result.get("status", "in_transit"),
                )

                user_id = package["user_id"]
                msg = (
                    f"📦 *Atualização: {package['name'] or package['code']}*\n\n"
                    f"🔖 Código: `{package['code']}`\n"
                    f"📍 *{last_event['description']}*\n"
                    f"📅 {last_event.get('date', 'Data não disponível')}\n"
                    f"📌 {last_event.get('location', '')}"
                )

                if result.get("status") == "delivered":
                    msg += "\n\n✅ *Encomenda entregue!*"

                try:
                    await app.bot.send_message(
                        chat_id=user_id,
                        text=msg,
                        parse_mode="Markdown",
                    )
                except Exception as e:
                    logger.warning(f"Não foi possível notificar usuário {user_id}: {e}")

        except Exception as e:
            logger.error(f"Erro ao verificar {package['code']}: {e}")

    logger.info(f"Verificação concluída. {len(packages)} encomendas verificadas.")


def main():
    config = Config.load()

    async def post_init(application: Application):
        db = Database(config.db_path)
        await db.init()

        tracker = TrackingService(config)
        handlers = BotHandlers(db, tracker)

        # Registra os handlers
        application.add_handler(CommandHandler("start", handlers.start))
        application.add_handler(CommandHandler("help", handlers.help_cmd))
        application.add_handler(CommandHandler("rastrear", handlers.track_cmd))
        application.add_handler(CommandHandler("minhas", handlers.my_packages))
        application.add_handler(CommandHandler("remover", handlers.remove_package))
        application.add_handler(CommandHandler("limpar", handlers.clear_packages))
        application.add_handler(CallbackQueryHandler(handlers.button_callback))
        application.add_handler(
            MessageHandler(filters.TEXT & ~filters.COMMAND, handlers.handle_text)
        )

        # Scheduler iniciado dentro do event loop do bot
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

    # run_polling gerencia o próprio event loop — não usar asyncio.run()
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()