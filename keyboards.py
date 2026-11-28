from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton


def subscription_keyboard(channels, links):

    buttons = []

    for i, link in enumerate(links):
        buttons.append([
            InlineKeyboardButton(
                text=f"{i + 1}-kanalga obuna bo'lish",
                url=link
            )
        ])

    buttons.append([
        InlineKeyboardButton(
            text="✅ Tekshirish",
            callback_data="check_sub"
        )
    ])

    return InlineKeyboardMarkup(
        inline_keyboard=buttons
    )


def approve_result_keyboard():

    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="✅ Natijani tasdiqlash",
                    callback_data="approve_result"
                )
            ]
        ]
    )
