"""
Trading Arena — bot do Telegram.

Fluxo do participante:
  /start  -> regras + link MEXC -> pede UID -> grava como 'pending' -> avisa admins
Admins aprovam (verificando o UID na rede de indicação) e o bot libera o grupo.
Ranking puxado da API de afiliado (auto) ou inserido manualmente (fallback).

Rodar:  python bot.py
"""
import logging
from datetime import datetime, timezone

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.constants import ParseMode
from telegram.ext import (
    Application,
    CommandHandler,
    ConversationHandler,
    MessageHandler,
    CallbackQueryHandler,
    ContextTypes,
    filters,
)

import config
import db
import mexc_affiliate as mexc

logging.basicConfig(
    format="%(asctime)s %(levelname)s %(name)s | %(message)s", level=logging.INFO
)
log = logging.getLogger("arena")

ASK_UID = 1  # estado da conversa de registro


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def _days_left() -> int:
    if not config.END_DATE:
        return 0
    end = datetime.strptime(config.END_DATE, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    return max(0, (end - datetime.now(timezone.utc)).days)


def _rules_text() -> str:
    return (
        f"🏆 <b>{config.EDITION_NAME}</b>\n\n"
        f"Disputa de {config.START_DATE} a {config.END_DATE}.\n"
        f"Prêmios: 1º {config.PRIZES[1]} · 2º {config.PRIZES[2]} · 3º {config.PRIZES[3]}\n\n"
        f"<b>Como entrar:</b>\n"
        f"1️⃣ Crie sua conta na MEXC pelo link oficial:\n{config.MEXC_REFERRAL_LINK}\n"
        f"2️⃣ Deposite no mínimo {int(config.MIN_CAPITAL_USDT)} USDT.\n"
        f"3️⃣ Me mande o seu <b>UID</b> da MEXC (só o número).\n\n"
        f"O ranking é por <b>{config.RANKING_METRIC}</b> e os dados vêm direto da MEXC — "
        f"não precisa mandar print de nada.\n\n"
        f"⚠️ Trading de futuros com alavancagem é de altíssimo risco. "
        f"Você opera por sua conta e risco; pode perder todo o capital."
    )


async def _notify_admins(context, text):
    if config.ADMIN_CHAT_ID:
        await context.bot.send_message(config.ADMIN_CHAT_ID, text, parse_mode=ParseMode.HTML)


# --------------------------------------------------------------------------- #
# Registro (ConversationHandler)
# --------------------------------------------------------------------------- #
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    existing = db.get(update.effective_user.id)
    if existing and existing["status"] == "approved":
        await update.message.reply_text("Você já está aprovado e na disputa. 🔥 Use /meulugar.")
        return ConversationHandler.END
    if existing and existing["status"] == "pending":
        await update.message.reply_text("Seu cadastro já está em análise. Te aviso na aprovação. ✅")
        return ConversationHandler.END

    kb = InlineKeyboardMarkup(
        [[InlineKeyboardButton("✅ Já criei conta — enviar meu UID", callback_data="send_uid")]]
    )
    await update.message.reply_text(_rules_text(), parse_mode=ParseMode.HTML,
                                    reply_markup=kb, disable_web_page_preview=True)
    return ASK_UID


async def ask_uid_button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.callback_query.answer()
    await update.callback_query.message.reply_text(
        "Manda aí o seu <b>UID da MEXC</b> (só o número, ex: 12345678).",
        parse_mode=ParseMode.HTML,
    )
    return ASK_UID


async def receive_uid(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.message.text.strip()
    if not uid.isdigit() or len(uid) < 5:
        await update.message.reply_text("UID inválido. Deve ser só números. Tenta de novo.")
        return ASK_UID

    if db.get_by_uid(uid):
        await update.message.reply_text(
            "Esse UID já está cadastrado por outra pessoa. "
            "Se for um engano, fala com um admin."
        )
        return ConversationHandler.END

    user = update.effective_user
    db.add_pending(user.id, user.username or user.first_name, uid)

    await update.message.reply_text(
        "Recebido! ✅ Seu UID entrou na fila de verificação.\n"
        "Assim que confirmarmos que a conta veio pelo link oficial, "
        "libero seu acesso ao grupo. Fica de olho aqui."
    )
    await _notify_admins(
        context,
        f"🆕 <b>Novo pendente</b>\n"
        f"Telegram: @{user.username or user.first_name} (<code>{user.id}</code>)\n"
        f"UID MEXC: <code>{uid}</code>\n"
        f"Use /aprovar {user.id}  ou  /reprovar {user.id}",
    )
    return ConversationHandler.END


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Cancelado. Use /start quando quiser entrar.")
    return ConversationHandler.END


# --------------------------------------------------------------------------- #
# Comandos públicos
# --------------------------------------------------------------------------- #
async def regras(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(_rules_text(), parse_mode=ParseMode.HTML,
                                    disable_web_page_preview=True)


async def prazo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(f"⏳ Faltam <b>{_days_left()} dias</b> pro fim da edição.",
                                    parse_mode=ParseMode.HTML)


def _format_ranking(limit=10):
    elig, nonelig = db.ranking(config.RANKING_METRIC, config.MIN_VOLUME_USDT)
    if not elig and not nonelig:
        return "Ranking ainda vazio. A disputa começa em breve. 🔥"
    medal = {1: "🥇", 2: "🥈", 3: "🥉"}
    lines = [f"📊 <b>RANKING — {config.EDITION_NAME}</b>", f"<i>{_days_left()} dias restantes</i>\n"]
    for i, p in enumerate(elig[:limit], 1):
        tag = medal.get(i, f"{i}.")
        val = p.get("pnl_pct")
        val_str = f"{val:+.1f}%" if val is not None else "—"
        lines.append(f"{tag} @{p['tg_username'] or p['mexc_uid']} — {val_str}")
    if nonelig:
        lines.append(f"\n<i>{len(nonelig)} ainda sem volume mínimo "
                     f"({int(config.MIN_VOLUME_USDT)} USDT) pra valer prêmio.</i>")
    return "\n".join(lines)


async def ranking_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(_format_ranking(), parse_mode=ParseMode.HTML)


async def meulugar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    me = db.get(update.effective_user.id)
    if not me or me["status"] != "approved":
        await update.message.reply_text("Você ainda não está na disputa. Use /start.")
        return
    elig, _ = db.ranking(config.RANKING_METRIC, config.MIN_VOLUME_USDT)
    pos = next((i for i, p in enumerate(elig, 1) if p["tg_id"] == me["tg_id"]), None)
    pnl = me.get("pnl_pct")
    pnl_str = f"{pnl:+.1f}%" if pnl is not None else "—"
    if pos:
        await update.message.reply_text(
            f"📍 Você está em <b>{pos}º</b> com <b>{pnl_str}</b>.\nVai fundo. 🔥",
            parse_mode=ParseMode.HTML)
    else:
        await update.message.reply_text(
            f"Seu PnL: <b>{pnl_str}</b>. Ainda falta volume mínimo pra entrar no ranking de prêmio.",
            parse_mode=ParseMode.HTML)


async def get_id(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Utilitário pra descobrir o ID de um chat/usuário."""
    await update.message.reply_text(
        f"chat_id: <code>{update.effective_chat.id}</code>\n"
        f"seu user_id: <code>{update.effective_user.id}</code>",
        parse_mode=ParseMode.HTML)


# --------------------------------------------------------------------------- #
# Comandos de admin
# --------------------------------------------------------------------------- #
def _admin_only(func):
    async def wrapper(update, context):
        if not config.is_admin(update.effective_user.id):
            return
        return await func(update, context)
    return wrapper


@_admin_only
async def pendentes(update: Update, context: ContextTypes.DEFAULT_TYPE):
    rows = db.list_pending()
    if not rows:
        await update.message.reply_text("Nenhum pendente. ✅")
        return
    txt = "<b>Pendentes:</b>\n" + "\n".join(
        f"• @{r['tg_username']} — UID <code>{r['mexc_uid']}</code> — "
        f"/aprovar {r['tg_id']} | /reprovar {r['tg_id']}"
        for r in rows
    )
    await update.message.reply_text(txt, parse_mode=ParseMode.HTML)


@_admin_only
async def aprovar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("Uso: /aprovar <tg_id>")
        return
    tg_id = int(context.args[0])
    p = db.get(tg_id)
    if not p:
        await update.message.reply_text("Não achei esse participante.")
        return

    # Verificação automática (se a API de afiliado estiver ligada)
    start_equity = start_volume = None
    if mexc.auto_sync_enabled():
        try:
            if not mexc.verify_uid_is_referral(p["mexc_uid"]):
                await update.message.reply_text(
                    f"❌ UID <code>{p['mexc_uid']}</code> NÃO está na sua rede de indicação. "
                    f"Conta não foi criada pelo seu link. Não aprove.",
                    parse_mode=ParseMode.HTML)
                return
            m = mexc.get_referee_metrics(p["mexc_uid"])
            start_equity, start_volume = m["equity"], m["volume"]
        except mexc.MexcNotConfigured:
            pass
        except Exception as e:
            await update.message.reply_text(f"⚠️ Erro na API ({e}). Aprovando em modo manual.")

    db.approve(tg_id, start_equity, start_volume)
    try:
        await context.bot.send_message(
            tg_id,
            f"✅ <b>Aprovado!</b> Você está oficialmente na {config.EDITION_NAME}.\n"
            f"Entra no grupo: {config.GROUP_INVITE_LINK}\n\nBoa disputa. 🔥",
            parse_mode=ParseMode.HTML, disable_web_page_preview=True)
    except Exception:
        pass
    await update.message.reply_text(f"Aprovado @{p['tg_username']}.")


@_admin_only
async def reprovar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("Uso: /reprovar <tg_id>")
        return
    tg_id = int(context.args[0])
    db.set_status(tg_id, "rejected")
    try:
        await context.bot.send_message(
            tg_id, "Seu cadastro não foi aprovado. Confirme que criou a conta pelo link oficial "
                   "e fale com um admin.")
    except Exception:
        pass
    await update.message.reply_text("Reprovado.")


@_admin_only
async def desclassificar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("Uso: /desclassificar <tg_id>")
        return
    db.set_status(int(context.args[0]), "disqualified")
    await update.message.reply_text("Desclassificado.")


@_admin_only
async def atualizar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Entrada MANUAL de métrica: /atualizar <tg_id> <pnl_pct> [volume]"""
    try:
        tg_id = int(context.args[0])
        pnl = float(context.args[1])
        volume = float(context.args[2]) if len(context.args) > 2 else (db.get(tg_id) or {}).get("cur_volume") or 0
    except (IndexError, ValueError):
        await update.message.reply_text("Uso: /atualizar <tg_id> <pnl_pct> [volume]")
        return
    p = db.get(tg_id)
    cur_equity = (p.get("start_equity") or 0) * (1 + pnl / 100) if p and p.get("start_equity") else None
    db.update_metrics(tg_id, cur_equity, volume, pnl)
    await update.message.reply_text(f"Atualizado: {pnl:+.1f}% / vol {volume:.0f}.")


@_admin_only
async def sync(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Puxa métricas de TODOS os aprovados via API de afiliado."""
    if not mexc.auto_sync_enabled():
        await update.message.reply_text(
            "Auto-sync desligado. Ligue MEXC_AUTO_SYNC=true e configure a credencial de afiliado.")
        return
    ok = fail = 0
    for p in db.approved_participants():
        try:
            m = mexc.get_referee_metrics(p["mexc_uid"])
            start = p.get("start_equity") or m["equity"]
            pnl = ((m["equity"] - start) / start * 100) if start else 0
            db.update_metrics(p["tg_id"], m["equity"], m["volume"], pnl)
            ok += 1
        except Exception as e:
            log.warning("sync falhou uid=%s: %s", p["mexc_uid"], e)
            fail += 1
    await update.message.reply_text(f"Sync: {ok} ok, {fail} falhas.")


@_admin_only
async def publicar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Publica o ranking no canal/grupo configurado."""
    target = config.PUBLIC_CHANNEL or config.ADMIN_CHAT_ID
    await context.bot.send_message(target, _format_ranking(), parse_mode=ParseMode.HTML)
    await update.message.reply_text("Publicado.")


@_admin_only
async def exportar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    import csv, io
    rows = db.approved_participants()
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["tg_id", "username", "uid", "start_equity", "cur_equity", "volume", "pnl_pct"])
    for r in rows:
        w.writerow([r["tg_id"], r["tg_username"], r["mexc_uid"], r.get("start_equity"),
                    r.get("cur_equity"), r.get("cur_volume"), r.get("pnl_pct")])
    buf.seek(0)
    await update.message.reply_document(document=buf.getvalue().encode(), filename="ranking.csv")


# --------------------------------------------------------------------------- #
# Job agendado: sync + publicação a cada 48h
# --------------------------------------------------------------------------- #
async def scheduled_update(context: ContextTypes.DEFAULT_TYPE):
    if mexc.auto_sync_enabled():
        for p in db.approved_participants():
            try:
                m = mexc.get_referee_metrics(p["mexc_uid"])
                start = p.get("start_equity") or m["equity"]
                pnl = ((m["equity"] - start) / start * 100) if start else 0
                db.update_metrics(p["tg_id"], m["equity"], m["volume"], pnl)
            except Exception as e:
                log.warning("scheduled sync uid=%s: %s", p["mexc_uid"], e)
    target = config.PUBLIC_CHANNEL or config.ADMIN_CHAT_ID
    if target:
        try:
            await context.bot.send_message(target, _format_ranking(), parse_mode=ParseMode.HTML)
        except Exception as e:
            log.warning("publicação agendada falhou: %s", e)


# --------------------------------------------------------------------------- #
# Bootstrap
# --------------------------------------------------------------------------- #
def main():
    db.init_db()
    app = Application.builder().token(config.BOT_TOKEN).build()

    reg = ConversationHandler(
        entry_points=[CommandHandler("start", start)],
        states={ASK_UID: [
            CallbackQueryHandler(ask_uid_button, pattern="^send_uid$"),
            MessageHandler(filters.TEXT & ~filters.COMMAND, receive_uid),
        ]},
        fallbacks=[CommandHandler("cancel", cancel)],
    )
    app.add_handler(reg)

    # públicos
    app.add_handler(CommandHandler("ranking", ranking_cmd))
    app.add_handler(CommandHandler("meulugar", meulugar))
    app.add_handler(CommandHandler("regras", regras))
    app.add_handler(CommandHandler("prazo", prazo))
    app.add_handler(CommandHandler("id", get_id))

    # admin
    app.add_handler(CommandHandler("pendentes", pendentes))
    app.add_handler(CommandHandler("aprovar", aprovar))
    app.add_handler(CommandHandler("reprovar", reprovar))
    app.add_handler(CommandHandler("desclassificar", desclassificar))
    app.add_handler(CommandHandler("atualizar", atualizar))
    app.add_handler(CommandHandler("sync", sync))
    app.add_handler(CommandHandler("publicar", publicar))
    app.add_handler(CommandHandler("exportar", exportar))

    # job a cada 48h (172800s); primeira execução em 60s
    if app.job_queue:
        app.job_queue.run_repeating(scheduled_update, interval=172800, first=60)

    log.info("Trading Arena bot iniciado. auto_sync=%s", mexc.auto_sync_enabled())
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
