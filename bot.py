import os, random, asyncio, time
import aiosqlite
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandStart
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton, FSInputFile
from aiogram.exceptions import TelegramRetryAfter, TelegramAPIError
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from config import CHANNELS, LINKS, WELCOME

bot = Bot(os.environ['BOT_TOKEN'])
admin = int(os.environ['ADMIN_ID'])
dp = Dispatcher()
DB = os.getenv('DB_PATH', '/data/bot.db')
class Form(StatesGroup):
    captcha = State()
    broadcast = State()
    confirm = State()

def keyboard(rows):
    return InlineKeyboardMarkup(inline_keyboard=rows)
def cb(text, data):
    return InlineKeyboardButton(text=text, callback_data=data)
async def query(sql, args=(), fetch=False):
    async with aiosqlite.connect(DB) as db:
        cur = await db.execute(sql, args)
        result = await cur.fetchall() if fetch else None
        await db.commit()
        return result
async def challenge(message, state):
    old = (await state.get_data()).get('pair')
    pair = (random.randint(1, 12), random.randint(1, 12))
    while pair == old:
        pair = (random.randint(1, 12), random.randint(1, 12))
    await state.set_state(Form.captcha)
    await state.update_data(pair=pair, answer=sum(pair))
    await message.answer(f'Решите пример: {pair[0]} + {pair[1]} = ?')
@dp.message(CommandStart(), F.chat.type == 'private')
async def start(m: Message, state: FSMContext):
    await query('INSERT INTO users(id, starts, last_seen) VALUES (?,1,?) ON CONFLICT(id) DO UPDATE SET starts=starts+1,last_seen=excluded.last_seen', (m.from_user.id,int(time.time())))
    await challenge(m,state)
@dp.message(Command('admin'), F.chat.type == 'private')
async def panel(m: Message, state: FSMContext):
    if m.from_user.id != admin: return
    await state.clear()
    await m.answer('Админ-панель', reply_markup=keyboard([[cb('Статистика','stats')],[cb('Рассылка','broadcast')]]))
@dp.message(Form.captcha, F.chat.type == 'private')
async def solve(m: Message,state: FSMContext):
    if (m.text or '').strip() != str((await state.get_data()).get('answer')):
        await m.answer('Неверно. Новый пример:')
        return await challenge(m,state)
    await state.clear()
    await state.update_data(verified=True)
    await query('UPDATE users SET captcha=1 WHERE id=?',(m.from_user.id,))
    rows = [[InlineKeyboardButton(text=name,url=url)] for name,chat,url in CHANNELS]
    rows.append([cb('Проверить подписку','check')])
    await m.answer('Подпишитесь на оба канала:',reply_markup=keyboard(rows))
@dp.callback_query(F.data == 'check')
async def check(c: CallbackQuery,state: FSMContext):
    if not (await state.get_data()).get('verified'):
        return await c.answer('Нажмите /start и пройдите капчу.',show_alert=True)
    try:
        for _,chat,_ in CHANNELS:
            member = await bot.get_chat_member(chat,c.from_user.id)
            if member.status in ('left','kicked') or (member.status == 'restricted' and not member.is_member):
                return await c.answer('Подпишитесь на оба канала.',show_alert=True)
    except TelegramAPIError:
        return await c.answer('Проверка недоступна. Попробуйте позже.',show_alert=True)
    await c.answer('Подписка подтверждена')
    await query('UPDATE users SET unlocked=1 WHERE id=?',(c.from_user.id,))
    kb=keyboard([[InlineKeyboardButton(text=name,url=url)] for name,url in LINKS])
    if os.path.isfile('banner.jpg'):
        await c.message.answer_photo(FSInputFile('banner.jpg'),caption=WELCOME,reply_markup=kb)
    else:
        await c.message.answer(WELCOME,reply_markup=kb)
@dp.callback_query(F.data.in_({'stats','broadcast','send','cancel'}))
async def admin_action(c: CallbackQuery,state: FSMContext):
    if c.from_user.id != admin: return await c.answer('Нет доступа',show_alert=True)
    await c.answer()
    if c.data == 'stats':
        row=(await query('SELECT COUNT(*),COALESCE(SUM(starts),0),COALESCE(SUM(captcha),0),COALESCE(SUM(unlocked),0),COALESCE(SUM(last_seen>=?),0) FROM users',(int(time.time())-86400,),True))[0]
        await c.message.answer('Пользователи: %s\nЗапуски: %s\nПрошли капчу: %s\nПолучили доступ: %s\nЗапускали за 24 часа: %s'%row)
    elif c.data == 'broadcast':
        await state.set_state(Form.broadcast)
        await c.message.answer('Отправьте текст, фото или видео для рассылки.')
    elif c.data == 'cancel':
        await state.clear(); await c.message.answer('Отменено.')
    elif c.data == 'send':
        if await state.get_state() != Form.confirm.state: return
        data=await state.get_data(); await state.clear()
        users=await query('SELECT id FROM users',fetch=True)
        ok=fail=0
        for (uid,) in users:
            try:
                try: await bot.copy_message(uid,data['chat'],data['message'])
                except TelegramRetryAfter as e:
                    await asyncio.sleep(e.retry_after+1)
                    await bot.copy_message(uid,data['chat'],data['message'])
                ok+=1
            except TelegramAPIError: fail+=1
            await asyncio.sleep(.06)
        await c.message.answer(f'Доставлено: {ok}\nОшибки: {fail}')
@dp.message(Form.broadcast, F.chat.type == 'private')
async def draft(m: Message,state: FSMContext):
    if m.from_user.id != admin: return
    if not (m.text or m.photo or m.video): return await m.answer('Нужен текст, фото или видео.')
    await state.set_state(Form.confirm)
    await state.update_data(chat=m.chat.id,message=m.message_id)
    await m.answer('Отправить всем пользователям?',reply_markup=keyboard([[cb('Отправить','send'),cb('Отмена','cancel')]]))
async def main():
    os.makedirs(os.path.dirname(os.path.abspath(DB)),exist_ok=True)
    await query('CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, starts INTEGER DEFAULT 0, last_seen INTEGER, captcha INTEGER DEFAULT 0, unlocked INTEGER DEFAULT 0)')
    await bot.delete_webhook(drop_pending_updates=False)
    await dp.start_polling(bot)
if __name__=='__main__': asyncio.run(main())
