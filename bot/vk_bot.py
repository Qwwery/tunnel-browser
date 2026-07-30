import os
import random
import time
from dotenv import load_dotenv
import vk_api
from vk_api import VkUpload
from vk_api.bot_longpoll import VkBotLongPoll, VkBotEventType
import requests
import json
from typing import Dict
import traceback
import base64
import tempfile


load_dotenv()
token = os.getenv('VK_TOKEN')
group_id = os.getenv('GROUP_ID')
user = os.getenv('USER_ID')
SERVER_URL = "http://127.0.0.1:5000"

vk_session = vk_api.VkApi(token=token)
vk = vk_session.get_api()
longpoll = VkBotLongPoll(vk_session, int(group_id))
upload = VkUpload(vk_session)

pending_inputs: Dict[int, int] = {}


def handle_help(user_id: int, *args):
    help_text = """🌐 **Команды браузера:**

🔹 *Навигация:*
• `ask <url>` — открыть страницу
• `link <номер>` — перейти по ссылке
• `back` / `forward` — назад / вперёд
• `enter` — нажать Enter

🔹 *Взаимодействие:*
• `input <номер> [текст]` — заполнить поле
• `click <номер>` — клик по кнопке из `buttons`
• `click <текст>` — клик по элементу с текстом

🔹 *Информация:*
• `upd` — обновить скриншот и списки
• `buttons` — пронумерованные кнопки
• `tabs` — список вкладок
• `tab <номер>` — переключить вкладку

💾 `save` — сохранить сессию"""

    vk.messages.send(user_id=user_id, message=help_text, random_id=random.randint(0, 2 ** 32))


def send_screenshot_from_base64(user_id: int, b64_data: str):
    """Декодирует base64, создает временный файл, загружает в ВК и удаляет"""
    if not b64_data:
        vk.messages.send(user_id=user_id, message="Error: Пустой скриншот", random_id=random.randint(0, 2 ** 32))
        return None

    try:
        image_bytes = base64.b64decode(b64_data)

        with tempfile.NamedTemporaryFile(suffix='.png', delete=False) as tmp:
            tmp.write(image_bytes)
            tmp_path = tmp.name

        photo = upload.photo_messages(photos=tmp_path, peer_id=user_id)
        attachment_id = f"photo{photo[0]['owner_id']}_{photo[0]['id']}"

        os.remove(tmp_path)

        return attachment_id

    except Exception as e:
        print(f"❌ Ошибка обработки base64 скриншота: {e}")
        vk.messages.send(user_id=user_id, message=f"Error: Не удалось загрузить скриншот ({e})",
                         random_id=random.randint(0, 2 ** 32))
        return None


def new_page(data, user_id):
    if 'error' in data:
        text_e = data['error']
        if 'timeout' in str(text_e).lower(): text_e = 'Timeout. (Возможно капча)'
        vk.messages.send(user_id=user_id, message=f'Error: {text_e}', random_id=random.randint(0, 2 ** 32))
        return

    attachment_id = None

    b64_data = data.get('screenshot_base64')
    if b64_data:
        attachment_id = send_screenshot_from_base64(user_id, b64_data)

    result_text = []
    links = data.get('links', [])
    if links:
        result_text.append("🔗 **Ссылки:**")
        for i, link in enumerate(links):
            link_text = link.get('text', 'Без текста')[:40]
            href_short = link.get('href', '').split('/')[2] if 'http' in link.get('href', '') else link.get('href', '')
            result_text.append(f"[link {i + 1}] {link_text} - {href_short}")

    result_text.append('\n' + '=' * 20 + '\n')

    textarea = data.get('textarea', [])
    if textarea:
        result_text.append("⌨️ **Поля ввода:**")
        for i, inp in enumerate(textarea):
            result_text.append(f"[input {i + 1}] {inp.get('text', '')}")

    final_text = '\n'.join(result_text)

    if final_text.strip():
        if attachment_id:
            lines = final_text.split('\n')
            current_chunk = ""
            first_chunk_sent = False

            for line in lines:
                if len(current_chunk) + len(line) + 1 > 4000:
                    if current_chunk.strip():
                        if not first_chunk_sent:
                            vk.messages.send(user_id=user_id, attachment=attachment_id, message=current_chunk.strip(),
                                             random_id=random.randint(0, 2 ** 32))
                            first_chunk_sent = True
                        else:
                            vk.messages.send(user_id=user_id, message=current_chunk.strip(),
                                             random_id=random.randint(0, 2 ** 32))
                        current_chunk = line + '\n'
                    else:
                        current_chunk = line + '\n'
                else:
                    current_chunk += line + '\n'

            if current_chunk.strip():
                if not first_chunk_sent:
                    vk.messages.send(user_id=user_id, attachment=attachment_id, message=current_chunk.strip(),
                                     random_id=random.randint(0, 2 ** 32))
                else:
                    vk.messages.send(user_id=user_id, message=current_chunk.strip(),
                                     random_id=random.randint(0, 2 ** 32))
        else:
            send_message_chunks(user_id, final_text, max_length=4000)


def send_message_chunks(user_id: int, text: str, max_length: int = 4000):
    if not text or not text.strip():
        return

    lines = text.split('\n')
    current_chunk = ""

    for line in lines:
        if len(current_chunk) + len(line) + 1 > max_length:
            if current_chunk.strip():
                vk.messages.send(
                    user_id=user_id,
                    message=current_chunk.strip(),
                    random_id=random.randint(0, 2 ** 32)
                )
            current_chunk = line + '\n'
        else:
            current_chunk += line + '\n'

    if current_chunk.strip():
        vk.messages.send(
            user_id=user_id,
            message=current_chunk.strip(),
            random_id=random.randint(0, 2 ** 32)
        )


def ask(user_id, text, new_tab=False):
    url = text
    user_id = int(user_id)
    info = {'user_id': user_id, 'url': url, 'new_tab': new_tab}
    respon = requests.post(f'{SERVER_URL}/ask', json=info, timeout=65)
    new_page(respon.json(), user_id)


def link(user_id, link_index):
    user_id = int(user_id)
    link_index = int(link_index)
    info = {'user_id': user_id, 'link_index': link_index}
    respon = requests.post(f'{SERVER_URL}/link', json=info, timeout=65)
    new_page(respon.json(), user_id)


def input_label(user_id, input_index, *text):
    user_id = int(user_id)
    input_index = int(input_index)

    if text:
        info = {
            'user_id': user_id,
            'input_index': input_index,
            'text': " ".join(text)
        }
        try:
            respon = requests.post(f'{SERVER_URL}/input', json=info, timeout=65)
            new_page(respon.json(), user_id)
        except Exception as e:
            traceback.print_exc()
            vk.messages.send(user_id=user_id, message=f'Error: {e}', random_id=random.randint(0, 2 ** 32))
    else:
        pending_inputs[user_id] = input_index
        vk.messages.send(user_id=user_id, message="Введите текст:", random_id=random.randint(0, 2 ** 32))


def handle_click(user_id: int, *args):
    if not args:
        vk.messages.send(user_id=user_id, message="Использование: click <номер> или click <текст>",
                         random_id=random.randint(0, 2 ** 32))
        return

    try:
        button_index = int(args[0])
        vk.messages.send(user_id=user_id, message=f"⏳ Кликаю по кнопке №{button_index}...",
                         random_id=random.randint(0, 2 ** 32))

        info = {'user_id': user_id, 'button_index': button_index}
        respon = requests.post(f"{SERVER_URL}/click_index", json=info, timeout=65)
        respon.raise_for_status()
        new_page(respon.json(), user_id)

    except ValueError:
        search_text = " ".join(args)
        vk.messages.send(user_id=user_id, message=f"⏳ Ищу и нажимаю '{search_text}'...",
                         random_id=random.randint(0, 2 ** 32))

        info = {'user_id': user_id, 'search_text': search_text}
        try:
            respon = requests.post(f"{SERVER_URL}/click", json=info, timeout=65)
            respon.raise_for_status()
            new_page(respon.json(), user_id)
        except requests.exceptions.HTTPError:
            vk.messages.send(user_id=user_id, message=f"❌ Не найдено: '{search_text}'",
                             random_id=random.randint(0, 2 ** 32))
        except Exception as e:
            vk.messages.send(user_id=user_id, message=f"Ошибка при клике: {e}", random_id=random.randint(0, 2 ** 32))

    except requests.exceptions.HTTPError:
        error_data = respon.json()
        vk.messages.send(user_id=user_id, message=f"❌ Ошибка: {error_data.get('detail', 'Неизвестная ошибка')}",
                         random_id=random.randint(0, 2 ** 32))
    except Exception as e:
        vk.messages.send(user_id=user_id, message=f"Ошибка: {e}", random_id=random.randint(0, 2 ** 32))


def handle_buttons(user_id: int, *args):
    vk.messages.send(user_id=user_id, message="⏳ Ищу все кнопки на странице...", random_id=random.randint(0, 2 ** 32))
    info = {'user_id': user_id, 'url': '', 'new_tab': False}
    try:
        respon = requests.post(f"{SERVER_URL}/buttons", json=info, timeout=65)
        respon.raise_for_status()
        new_page(respon.json(), user_id)
    except Exception as e:
        traceback.print_exc()
        vk.messages.send(user_id=user_id, message=f'Error: {e}', random_id=random.randint(0, 2 ** 32))


def update_info(user_id):
    info = {'user_id': user_id}
    try:
        respon = requests.post(f"{SERVER_URL}/update_info", json=info, timeout=65)
        respon.raise_for_status()
        new_page(respon.json(), user_id)
    except Exception as e:
        vk.messages.send(user_id=user_id, message=f'Error: {e}', random_id=random.randint(0, 2 ** 32))


def handle_back(user_id: int, *args):
    vk.messages.send(user_id=user_id, message="⏳ Возвращаюсь назад...", random_id=random.randint(0, 2 ** 32))
    info = {'user_id': user_id}
    try:
        respon = requests.post(f"{SERVER_URL}/back", json=info, timeout=65)
        respon.raise_for_status()
        new_page(respon.json(), user_id)
    except Exception as e:
        vk.messages.send(user_id=user_id, message=f"Ошибка: {e}", random_id=random.randint(0, 2 ** 32))


def handle_forward(user_id: int, *args):
    vk.messages.send(user_id=user_id, message="⏳ Перехожу вперед...", random_id=random.randint(0, 2 ** 32))
    info = {'user_id': user_id}
    try:
        respon = requests.post(f"{SERVER_URL}/forward", json=info, timeout=65)
        respon.raise_for_status()
        new_page(respon.json(), user_id)
    except Exception as e:
        vk.messages.send(user_id=user_id, message=f"Ошибка: {e}", random_id=random.randint(0, 2 ** 32))


def handle_enter(user_id: int, *args):
    vk.messages.send(user_id=user_id, message="⏳ Нажимаю Enter...", random_id=random.randint(0, 2 ** 32))
    info = {'user_id': user_id}
    try:
        respon = requests.post(f"{SERVER_URL}/enter", json=info, timeout=65)
        respon.raise_for_status()
        new_page(respon.json(), user_id)
    except Exception as e:
        vk.messages.send(user_id=user_id, message=f"Ошибка: {e}", random_id=random.randint(0, 2 ** 32))


def handle_tabs(user_id: int, *args):
    """Показывает список открытых вкладок"""
    vk.messages.send(user_id=user_id, message="⏳ Получаю список вкладок...", random_id=random.randint(0, 2 ** 32))

    info = {'user_id': user_id}
    try:
        respon = requests.post(f"{SERVER_URL}/tabs", json=info, timeout=65)
        respon.raise_for_status()
        data = respon.json()

        attachment_id = None
        b64_data = data.get('screenshot_base64')
        if b64_data:
            attachment_id = send_screenshot_from_base64(user_id, b64_data)

        tabs = data.get('tabs', [])
        result_text = ["🗂️ **Открытые вкладки:**", ""]

        for tab in tabs:
            active_marker = "🟢 " if tab.get('is_active') else "⚪ "
            result_text.append(f"{active_marker}[tab {tab['index']}] {tab['title']}")
            result_text.append(f"   {tab['url']}")
            result_text.append("")

        final_text = '\n'.join(result_text)

        if attachment_id:
            vk.messages.send(user_id=user_id, attachment=attachment_id, message=final_text,
                             random_id=random.randint(0, 2 ** 32))
        else:
            send_message_chunks(user_id, final_text, max_length=4000)

    except Exception as e:
        vk.messages.send(user_id=user_id, message=f"❌ Ошибка: {e}", random_id=random.randint(0, 2 ** 32))


def handle_tab_switch(user_id: int, *args):
    """Переключается на вкладку по номеру"""
    if not args:
        vk.messages.send(user_id=user_id, message="Использование: tab <номер>", random_id=random.randint(0, 2 ** 32))
        return

    try:
        tab_index = int(args[0])
        vk.messages.send(user_id=user_id, message=f"⏳ Переключаюсь на вкладку №{tab_index}...",
                         random_id=random.randint(0, 2 ** 32))

        info = {'user_id': user_id, 'tab_index': tab_index}
        respon = requests.post(f"{SERVER_URL}/tab", json=info, timeout=65)
        respon.raise_for_status()
        data = respon.json()
        new_page(data, user_id)

    except ValueError:
        vk.messages.send(user_id=user_id, message="Номер вкладки должен быть числом!",
                         random_id=random.randint(0, 2 ** 32))
    except requests.exceptions.HTTPError:
        error_data = respon.json()
        vk.messages.send(user_id=user_id, message=f"❌ {error_data.get('detail', 'Неизвестная ошибка')}",
                         random_id=random.randint(0, 2 ** 32))
    except Exception as e:
        vk.messages.send(user_id=user_id, message=f"❌ Ошибка: {e}", random_id=random.randint(0, 2 ** 32))


methods = {
    'ask': ask,
    'link': link,
    'input': input_label,
    'click': handle_click,
    'buttons': handle_buttons,
    'upd': update_info,
    'back': handle_back,
    'forward': handle_forward,
    'enter': handle_enter,
    'tabs': handle_tabs,
    'tab': handle_tab_switch,
    'help': help
}

while True:
    try:
        print("Ожидание событий...")
        for event in longpoll.listen():
            if event.type == VkBotEventType.MESSAGE_NEW:
                message = event.object.message
                user_id = message['from_id']
                if user_id != user:
                    vk.messages.send(user_id=user_id, message='Доступ запрещен! Вы не входите в список пользователей.\nЧитайте инструкцию в закреплённом посте сообществе\nПо всем вопросам: @https.http',
                                     random_id=random.randint(0, 2 ** 32))
                    continue

                raw_text = message['text'].strip()

                if not raw_text:
                    continue

                print(f"Получено сообщение от [{user_id}]: {raw_text}")

                try:
                    # 1. Проверка ожидаемого ввода
                    if user_id in pending_inputs:
                        expected_index = pending_inputs[user_id]
                        del pending_inputs[user_id]
                        input_label(user_id, expected_index, raw_text)
                        continue  # Прерываем, чтобы текст не ушел в парсер команд

                    # 2. Обработка команд
                    parts = raw_text.split()
                    command = parts[0].lower()  # .lower() применяем ТОЛЬКО к команде
                    args = parts[1:]

                    print(f"{command}:", *args)
                    methods[command](user_id, *args)

                except KeyError:
                    vk.messages.send(user_id=user_id, message='Неизвестная команда',
                                     random_id=random.randint(0, 2 ** 32))
                except Exception as e:
                    vk.messages.send(user_id=user_id, message=f'Error: {e}', random_id=random.randint(0, 2 ** 32))
                    traceback.print_exc()

    except Exception as e:
        print(f"Ошибка Long Poll: {e}")
        print("Перезагрузка...")
        time.sleep(3)