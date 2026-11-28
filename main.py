import asyncio
import html
import logging
import uuid

from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.base import StorageKey
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import CallbackQuery, Message, PollAnswer

from config import ADMIN_GROUP_ID, BOT_TOKEN, REQUIRED_CHANNELS
from keyboards import approve_result_keyboard, subscription_keyboard
from questions import QUIZ_QUESTIONS

logging.basicConfig(level=logging.INFO)

storage = MemoryStorage()
bot = Bot(token=BOT_TOKEN)
dp = Dispatcher(storage=storage)

# poll_id -> foydalanuvchi va chat ma'lumotlari
active_polls: dict[str, dict] = {}
# result_id -> natija matni (admin tasdiqlaganda yangilash uchun)
results_store: dict[str, str] = {}


class QuizStates(StatesGroup):
    waiting_for_name = State()
    in_quiz = State()


def get_user_fsm_context(user_id: int, chat_id: int) -> FSMContext:
    key = StorageKey(bot_id=bot.id, chat_id=chat_id, user_id=user_id)
    return FSMContext(storage=storage, key=key)


async def is_subscribed_all(user_id: int) -> bool:
    if not REQUIRED_CHANNELS:
        return True

    for channel in REQUIRED_CHANNELS:
        if isinstance(channel, int):
            ch_id: int | str = channel
        else:
            ch_str = str(channel).strip()
            ch_id = int(ch_str) if ch_str.lstrip("-").isdigit() else ch_str

        try:
            member = await bot.get_chat_member(chat_id=ch_id, user_id=user_id)
            if member.status in {"left", "kicked"}:
                return False
        except Exception as e:
            logging.warning("Kanal tekshirishda xato (%s): %s", channel, e)
            return False

    return True


async def send_question_poll(chat_id: int, user_id: int, state: FSMContext) -> None:
    data = await state.get_data()
    q_index: int = data.get("q_index", 0)

    if q_index >= len(QUIZ_QUESTIONS):
        await finish_quiz(chat_id=chat_id, user_id=user_id, state=state)
        return

    q = QUIZ_QUESTIONS[q_index]
    poll_msg = await bot.send_poll(
        chat_id=chat_id,
        question=q["question"],
        options=q["options"],
        type="quiz",
        correct_option_id=q["correct_option_id"],
        is_anonymous=False,
    )

    if poll_msg.poll:
        active_polls[poll_msg.poll.id] = {
            "user_id": user_id,
            "chat_id": chat_id,
            "q_index": q_index,
            "correct_option_id": q["correct_option_id"],
        }


async def finish_quiz(chat_id: int, user_id: int, state: FSMContext) -> None:
    data = await state.get_data()
    raw_name: str = data.get("name", "Noma'lum")
    safe_name = html.escape(raw_name)
    username: str = data.get("username", "")
    correct: int = data.get("correct", 0)
    wrong: int = data.get("wrong", 0)
    total = len(QUIZ_QUESTIONS)
    percent = round((correct / total) * 100, 1) if total else 0.0

    user_link = f"@{html.escape(username)}" if username else f"ID: {user_id}"

    user_summary = (
        f"🎉 <b>Test yakunlandi!</b>\n\n"
        f"👤 Ism: <b>{safe_name}</b>\n"
        f"📊 Daraja: <b>English A1</b>\n"
        f"✅ To'g'ri javoblar: <b>{correct}</b> / {total}\n"
        f"❌ Noto'g'ri javoblar: <b>{wrong}</b> / {total}\n"
        f"📈 Natija: <b>{percent}%</b>"
    )
    await bot.send_message(chat_id=chat_id, text=user_summary, parse_mode="HTML")

    result_id = uuid.uuid4().hex[:10]
    group_text = (
        f"📝 <b>Yangi Quiz Natijasi</b>\n\n"
        f"👤 Ism: <b>{safe_name}</b> ({user_link})\n"
        f"📚 Test: <b>English A1 ({total} savol)</b>\n"
        f"✅ To'g'ri: <b>{correct}</b>\n"
        f"❌ Noto'g'ri: <b>{wrong}</b>\n"
        f"📈 Foiz: <b>{percent}%</b>"
    )
    results_store[result_id] = group_text

    if ADMIN_GROUP_ID:
        await bot.send_message(
            chat_id=ADMIN_GROUP_ID,
            text=group_text,
            parse_mode="HTML",
            reply_markup=approve_result_keyboard(),
        )

    await state.clear()


@dp.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext) -> None:
    await state.clear()
    if not message.from_user:
        return

    if not await is_subscribed_all(message.from_user.id):
        await message.answer(
            "Botdan foydalanish uchun quyidagi majburiy kanallarga obuna bo'ling:",
            reply_markup=subscription_keyboard(REQUIRED_CHANNELS),
        )
        return

    await state.set_state(QuizStates.waiting_for_name)
    await message.answer("Assalomu alaykum! Iltimos, ismingizni kiriting:")


@dp.callback_query(F.data == "check_sub")
async def cb_check_sub(callback: CallbackQuery, state: FSMContext) -> None:
    if not callback.from_user or not callback.message:
        return

    if await is_subscribed_all(callback.from_user.id):
        await callback.message.delete()
        await state.set_state(QuizStates.waiting_for_name)
        await callback.message.answer("✅ Obuna tasdiqlandi! Endi ismingizni kiriting:")
        await callback.answer()
    else:
        await callback.answer("❌ Hali barcha kanallarga obuna bo'lmadingiz!", show_alert=True)


@dp.message(QuizStates.waiting_for_name)
async def process_name(message: Message, state: FSMContext) -> None:
    if not message.from_user:
        return

    name = (message.text or "").strip()
    if len(name) < 2:
        await message.answer("Iltimos, haqiqiy ismingizni kiriting (kamida 2 harf).")
        return

    await state.update_data(
        name=name,
        username=message.from_user.username or "",
        q_index=0,
        correct=0,
        wrong=0,
    )
    await state.set_state(QuizStates.in_quiz)
    total = len(QUIZ_QUESTIONS)
    await message.answer(
        f"Rahmat, <b>{html.escape(name)}</b>! {total} ta A1 darajadagi ingliz tili savoli boshlanmoqda.",
        parse_mode="HTML",
    )
    await send_question_poll(
        chat_id=message.chat.id,
        user_id=message.from_user.id,
        state=state,
    )


@dp.poll_answer()
async def handle_poll_answer(poll_answer: PollAnswer) -> None:
    session = active_polls.pop(poll_answer.poll_id, None)
    if not session or not poll_answer.user:
        return

    user_id: int = session["user_id"]
    chat_id: int = session["chat_id"]
    q_index: int = session["q_index"]
    correct_option_id: int = session["correct_option_id"]

    state = get_user_fsm_context(user_id=user_id, chat_id=chat_id)
    data = await state.get_data()

    chosen = poll_answer.option_ids[0] if poll_answer.option_ids else -1
    correct = data.get("correct", 0)
    wrong = data.get("wrong", 0)

    if chosen == correct_option_id:
        correct += 1
    else:
        wrong += 1

    await state.update_data(q_index=q_index + 1, correct=correct, wrong=wrong)
    await send_question_poll(chat_id=chat_id, user_id=user_id, state=state)


@dp.callback_query(F.data.startswith("approve:"))
async def cb_approve_result(callback: CallbackQuery) -> None:
    if not callback.data or not callback.message:
        return

    result_id = callback.data.split(":", maxsplit=1)[1]
    base_text = results_store.get(result_id) or (callback.message.html_text or callback.message.text or "")

    approved_text = f"{base_text}\n\n✅ <b>Tasdiqlangan</b>"
    await callback.message.edit_text(
        text=approved_text,
        parse_mode="HTML",
        reply_markup=None,
    )
    await callback.answer("Natija tasdiqlandi!")


async def main() -> None:
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())