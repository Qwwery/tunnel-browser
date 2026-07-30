from playwright.async_api import async_playwright, Playwright, Page, Browser, BrowserContext
from typing import Dict, Optional, List
import base64
import time
import os
from PIL import Image, ImageDraw, ImageFont
import io
import time
import json

class BrowserManager:
    def __init__(self):
        self.playwright: Optional[Playwright] = None
        self.browser: Optional[Browser] = None
        self.contexts: Dict[int, BrowserContext] = {}
        self.link_snapshot: Dict[int, List[str]] = {}
        self.input_snapshot: Dict[int, List[int]] = {}
        self.clickable_snapshot: Dict[int, List[dict]] = {}
        self.active_tab_index: Dict[int, int] = {}

        self.storage_dir = "storage"
        os.makedirs(self.storage_dir, exist_ok=True)
        os.makedirs("../screenshots", exist_ok=True)

    async def start(self):
        self.playwright = await async_playwright().start()
        self.browser = await self.playwright.chromium.launch(headless=True)
        await self.load_all_cookies()

    async def stop(self):
        await self.save_all_tabs()
        await self.save_all_cookies()

        for context in self.contexts.values():
            await context.close()
        self.contexts.clear()
        self.active_tab_index.clear()
        self.link_snapshot.clear()
        self.input_snapshot.clear()
        self.clickable_snapshot.clear()

        if self.browser:
            await self.browser.close()
            self.browser = None

        if self.playwright:
            await self.playwright.stop()
            self.playwright = None

    async def get_context(self, user_id: int) -> BrowserContext:

        if user_id in self.contexts:
            return self.contexts[user_id]


        storage_file = os.path.join(self.storage_dir, f"user_{user_id}.json")
        if os.path.exists(storage_file):
            self.contexts[user_id] = await self.browser.new_context(storage_state=storage_file)
            print(f"✅ Загружены куки для пользователя {user_id}")
        else:
            self.contexts[user_id] = await self.browser.new_context()


        await self.load_user_tabs(user_id)

        return self.contexts[user_id]

    async def save_user_cookies(self, user_id: int):
        if user_id in self.contexts:
            storage_file = os.path.join(self.storage_dir, f"user_{user_id}.json")
            await self.contexts[user_id].storage_state(path=storage_file)
            print(f"Сохранены куки для пользователя {user_id}")

    async def save_all_cookies(self):
        print("Сохранение куки всех пользователей...")
        for user_id in list(self.contexts.keys()):
            await self.save_user_cookies(user_id)

    async def load_all_cookies(self):
        if os.path.exists(self.storage_dir):
            files = [f for f in os.listdir(self.storage_dir) if f.startswith("user_") and f.endswith(".json")]
            print(f"Найдено {len(files)} сохраненных сессий")

    async def navigate_to(self, user_id: int, url: str) -> Page:
        context = await self.get_context(user_id)
        pages = context.pages
        page = pages[-1] if pages else await context.new_page()
        await page.goto(url, timeout=60000, wait_until='domcontentloaded')
        return page

    async def get_active_page(self, user_id: int) -> Page:
        context = await self.get_context(user_id)
        pages = context.pages

        if not pages:
            return await context.new_page()


        active_idx = self.active_tab_index.get(user_id, len(pages) - 1)


        if active_idx >= len(pages):
            active_idx = len(pages) - 1
            self.active_tab_index[user_id] = active_idx

        return pages[active_idx]


    async def screenshot_base64(self, user_id: int, page: Page = None) -> str:
        if not page:
            page = await self.get_active_page(user_id)

        screenshot_bytes = await page.screenshot(full_page=False)
        return base64.b64encode(screenshot_bytes).decode('utf-8')


    async def navigate_current(self, user_id: int, url: str) -> Page:
        page = await self.get_active_page(user_id)
        await page.goto(url, timeout=60000, wait_until='domcontentloaded')
        return page

    async def open_new_tab(self, user_id: int, url: str) -> Page:
        context = await self.get_context(user_id)
        page = await context.new_page()
        await page.goto(url, timeout=60000, wait_until='domcontentloaded')


        self.active_tab_index[user_id] = len(context.pages) - 1


        if user_id in self.link_snapshot:
            del self.link_snapshot[user_id]
        if user_id in self.input_snapshot:
            del self.input_snapshot[user_id]
        if user_id in self.clickable_snapshot:
            del self.clickable_snapshot[user_id]

        return page


    async def screenshot(self, user_id: int, page: Page=None) -> str:
        if not page:
            page = await self.get_active_page(user_id)
        name_file = f'../screenshots/screen_{user_id}_{int(time.time())}.png'
        await page.screenshot(path=name_file)
        return name_file

    async def go_back(self, user_id: int) -> Page:
        """Возвращается на предыдущую страницу"""
        page = await self.get_active_page(user_id)
        await page.go_back(timeout=60000, wait_until='domcontentloaded')


        if user_id in self.link_snapshot:
            del self.link_snapshot[user_id]
        if user_id in self.input_snapshot:
            del self.input_snapshot[user_id]

        return page


    async def go_forward(self, user_id: int) -> Page:
        """Переходит на следующую страницу (если была навигация назад)"""
        page = await self.get_active_page(user_id)
        await page.go_forward(timeout=60000, wait_until='domcontentloaded')

        if user_id in self.link_snapshot:
            del self.link_snapshot[user_id]
        if user_id in self.input_snapshot:
            del self.input_snapshot[user_id]

        return page


    async def press_enter(self, user_id: int) -> Page:
        """Имитирует нажатие Enter в активном поле ввода"""
        page = await self.get_active_page(user_id)
        await page.keyboard.press('Enter')
        await page.wait_for_load_state('domcontentloaded')


        if user_id in self.link_snapshot:
            del self.link_snapshot[user_id]
        if user_id in self.input_snapshot:
            del self.input_snapshot[user_id]

        return page

    async def screenshot_base64(self, user_id: int, page: Page = None) -> str:
        """Возвращает скриншот как base64 строку, минуя диск"""
        if not page:
            page = await self.get_active_page(user_id)

        screenshot_bytes = await page.screenshot(full_page=False)
        return base64.b64encode(screenshot_bytes).decode('utf-8')

    async def get_clickable_screenshot_base64(self, user_id: int) -> tuple:
        """Возвращает скриншот с кнопками как base64, минуя диск"""
        page = await self.get_active_page(user_id)

        elements = await page.locator(
            'button, a, [role="button"], [onclick], .btn, .button, input[type="submit"]').all()
        clickable_boxes = []

        for i, el in enumerate(elements):
            try:
                if await el.is_visible():
                    box = await el.bounding_box()
                    if box and box['width'] > 5 and box['height'] > 5:
                        element_id = await el.get_attribute('id')
                        element_name = await el.get_attribute('name')
                        element_testid = await el.get_attribute('data-testid')

                        if element_id:
                            selector = f'#{element_id}'
                        elif element_testid:
                            selector = f'[data-testid="{element_testid}"]'
                        elif element_name:
                            tag = await el.evaluate('e => e.tagName.toLowerCase()')
                            selector = f'{tag}[name="{element_name}"]'
                        else:
                            selector = None

                        clickable_boxes.append({
                            'x': box['x'], 'y': box['y'], 'width': box['width'], 'height': box['height'],
                            'index': len(clickable_boxes) + 1, 'selector': selector
                        })
            except:
                continue

        self.clickable_snapshot[user_id] = clickable_boxes
        screenshot_bytes = await page.screenshot(full_page=False)

        image = Image.open(io.BytesIO(screenshot_bytes))
        draw = ImageDraw.Draw(image)
        try:
            font = ImageFont.truetype("arial.ttf", 20)
        except:
            font = ImageFont.load_default()

        for item in clickable_boxes:
            x, y, w, h, index = item['x'], item['y'], item['width'], item['height'], item['index']
            circle_x, circle_y = x + w - 15, y + 5
            draw.ellipse([circle_x - 12, circle_y - 12, circle_x + 12, circle_y + 12], fill='red', outline='white',
                         width=2)
            text = str(index)
            text_bbox = draw.textbbox((0, 0), text, font=font)
            draw.text((circle_x - (text_bbox[2] - text_bbox[0]) / 2, circle_y - (text_bbox[3] - text_bbox[1]) / 2),
                      text, fill='white', font=font)


        output_buffer = io.BytesIO()
        image.save(output_buffer, format='PNG')
        image.close()
        return base64.b64encode(output_buffer.getvalue()).decode('utf-8'), clickable_boxes

    async def links(self, user_id: int, page: Page = None) -> dict[str, str]:
        if not page:
            page = await self.get_active_page(user_id)

        raw_links = await page.eval_on_selector_all(
            'a[href]',
            '''elements => elements
                .map(e => ({
                    text: e.innerText.trim(),
                    href: e.href
                }))
                .filter(link => link.href && link.text)'''
        )


        unique_links = list({link['href']: link for link in raw_links}.values())

        self.link_snapshot[user_id] = [link['href'] for link in unique_links]

        return unique_links

    async def get_inputs(self, user_id: int, page: Page = None) -> list:
        """Находит все поля ввода, включая contenteditable"""
        if not page:
            page = await self.get_active_page(user_id)


        elements = await page.eval_on_selector_all(
            'input:not([type="hidden"]):not([type="submit"]):not([type="button"]):not([type="checkbox"]):not([type="radio"]):not([type="file"]):not([type="image"]):not([type="range"]):not([type="color"]), textarea, select, [contenteditable="true"], [contenteditable=""]',
            '''elements => elements.map((e, i) => {
                const id = e.id ? e.id.trim() : '';
                const name = e.name ? e.name.trim() : '';
                const isContentEditable = e.contentEditable === 'true' || e.contentEditable === '';

                let identifier = '';
                let is_generated = false;

                if (id) {
                    identifier = id;
                } else if (name) {
                    identifier = name;
                } else {
                    identifier = `nth_${i}`;
                    is_generated = true;
                }

                // Для contenteditable берем data-placeholder, aria-label или обычный placeholder
                let text = '';
                if (isContentEditable) {
                    text = e.getAttribute('data-placeholder') || e.getAttribute('aria-label') || e.placeholder || name || id || `Поле ввода ${i + 1}`;
                } else {
                    text = e.placeholder || name || id || `Поле ввода ${i + 1}`;
                }

                return { 
                    text: text.trim(),
                    identifier: identifier,
                    is_generated: is_generated,
                    global_index: i,
                    is_contenteditable: isContentEditable
                };
            })'''
        )

        self.input_snapshot[user_id] = elements
        return elements

    async def fill_input(self, user_id: int, input_index: int, text: str) -> Page:
        """Заполняет поле, включая contenteditable"""
        page = await self.get_active_page(user_id)

        if user_id not in self.input_snapshot:
            raise ValueError("Сначала получите список полей ввода (обновите страницу)")

        elements_info = self.input_snapshot[user_id]
        actual_index = input_index - 1

        if 0 <= actual_index < len(elements_info):
            target = elements_info[actual_index]


            if target.get('is_generated'):
                selector = 'input:not([type="hidden"]):not([type="submit"]):not([type="button"]):not([type="checkbox"]):not([type="radio"]):not([type="file"]):not([type="image"]):not([type="range"]):not([type="color"]), textarea, select, [contenteditable="true"], [contenteditable=""]'
                locator = page.locator(selector).nth(target['global_index'])
                print(f"✅ Заполняем поле по индексу (nth {target['global_index']}), текст: '{text}'")


                if target.get('is_contenteditable'):
                    await locator.click()
                    await page.keyboard.type(text, delay=50)
                else:
                    await locator.fill(text, timeout=5000)
                return page


            else:
                target_id_or_name = target['identifier']
                selectors = [
                    f'input[id="{target_id_or_name}"]',
                    f'textarea[id="{target_id_or_name}"]',
                    f'select[id="{target_id_or_name}"]',
                    f'[contenteditable="true"][id="{target_id_or_name}"]',
                    f'[contenteditable=""][id="{target_id_or_name}"]',
                    f'input[name="{target_id_or_name}"]',
                    f'textarea[name="{target_id_or_name}"]',
                    f'select[name="{target_id_or_name}"]',
                    f'[contenteditable="true"][name="{target_id_or_name}"]',
                    f'[contenteditable=""][name="{target_id_or_name}"]',
                ]

                for selector in selectors:
                    try:
                        locator = page.locator(selector)
                        if await locator.count() > 0:
                            print(f"✅ Заполняем поле по селектору: {selector}, текст: '{text}'")


                            if target.get('is_contenteditable'):
                                await locator.click()
                                await page.keyboard.type(text, delay=50)
                            else:
                                await locator.first.fill(text, timeout=5000)
                            return page
                    except Exception:
                        continue

                raise ValueError(f"Не удалось найти поле с реальным id/name '{target_id_or_name}'.")
        else:
            raise ValueError(f"Поля под номером {input_index} не существует. Всего полей: {len(elements_info)}")


    async def get_clickables(self, user_id: int) -> list:
        """Возвращает список кликабельных элементов с 'умным' извлечением текста"""
        page = await self.get_active_page(user_id)


        elements = await page.locator('button, a, [role="button"], [onclick], .btn, .button').all()

        result = []
        for i, el in enumerate(elements):

            if not await el.is_visible():
                continue


            text = (await el.inner_text()).strip()


            if not text:
                text = await el.get_attribute('aria-label')


            if not text:
                text = await el.get_attribute('title')


            if not text:
                img = el.locator('img')
                if await img.count() > 0:
                    text = await img.first.get_attribute('alt')


            if not text:
                text = f"[Безымянная кнопка/иконка #{i + 1}]"
            else:

                text = text[:50] + "..." if len(text) > 50 else text

            result.append({
                'index': i + 1,
                'text': text,
                'nth': i
            })

        return result


    async def click_by_text(self, user_id: int, search_text: str) -> Page:
        page = await self.get_active_page(user_id)
        try:
            await page.get_by_role("button", name=search_text, exact=False).click(timeout=5000)
        except Exception:
            try:
                await page.get_by_text(search_text, exact=False).first.click(timeout=5000)
            except Exception as e:
                raise ValueError(f"Не удалось найти элемент с текстом '{search_text}'")

        await page.wait_for_load_state('domcontentloaded')
        return page

    async def get_clickable_screenshot(self, user_id: int) -> tuple:
        page = await self.get_active_page(user_id)

        elements = await page.locator(
            'button, a, [role="button"], [onclick], .btn, .button, input[type="submit"]').all()

        clickable_boxes = []
        for i, el in enumerate(elements):
            try:
                if await el.is_visible():
                    box = await el.bounding_box()
                    if box and box['width'] > 5 and box['height'] > 5:


                        element_id = await el.get_attribute('id')
                        element_name = await el.get_attribute('name')
                        element_testid = await el.get_attribute('data-testid')

                        if element_id:
                            selector = f'#{element_id}'
                        elif element_testid:
                            selector = f'[data-testid="{element_testid}"]'
                        elif element_name:
                            tag = await el.evaluate('e => e.tagName.toLowerCase()')
                            selector = f'{tag}[name="{element_name}"]'
                        else:

                            selector = None

                        clickable_boxes.append({
                            'x': box['x'],
                            'y': box['y'],
                            'width': box['width'],
                            'height': box['height'],
                            'index': len(clickable_boxes) + 1,
                            'selector': selector,
                            'nth': i
                        })
            except:
                continue

        self.clickable_snapshot[user_id] = clickable_boxes

        screenshot_bytes = await page.screenshot(full_page=False)

        image = Image.open(io.BytesIO(screenshot_bytes))
        draw = ImageDraw.Draw(image)

        try:
            font = ImageFont.truetype("arial.ttf", 20)
        except:
            font = ImageFont.load_default()

        for item in clickable_boxes:
            x = item['x']
            y = item['y']
            w = item['width']
            h = item['height']
            index = item['index']

            circle_x = x + w - 15
            circle_y = y + 5
            draw.ellipse([circle_x - 12, circle_y - 12, circle_x + 12, circle_y + 12], fill='red', outline='white',
                         width=2)

            text = str(index)
            text_bbox = draw.textbbox((0, 0), text, font=font)
            text_width = text_bbox[2] - text_bbox[0]
            text_height = text_bbox[3] - text_bbox[1]
            draw.text((circle_x - text_width / 2, circle_y - text_height / 2), text, fill='white', font=font)

        filename = f"../screenshots/clickable_{user_id}_{int(time.time())}.png"
        image.save(filename, format='PNG')
        image.close()

        return filename, clickable_boxes

    async def click_by_index(self, user_id: int, button_index: int) -> Page:
        """Кликает по кнопке по её номеру из списка"""
        if user_id not in self.clickable_snapshot:
            raise ValueError("Сначала получите список кнопок командой 'buttons'")

        clickable_info = self.clickable_snapshot[user_id]
        actual_index = button_index - 1

        if 0 <= actual_index < len(clickable_info):
            button_data = clickable_info[actual_index]
            selector = button_data.get('selector')
            nth = button_data.get('nth')

            page = await self.get_active_page(user_id)

            if selector:
                print(f"🖱️ Клик по селектору: {selector}")
                try:
                    await page.locator(selector).click(timeout=5000)
                except Exception as e:
                    print(f"⚠️ Не удалось кликнуть по селектору {selector}, пробуем координаты")
                    center_x = button_data['x'] + button_data['width'] / 2
                    center_y = button_data['y'] + button_data['height'] / 2
                    await page.mouse.click(center_x, center_y)
            else:
                print(f"🖱️ Клик по координатам (нет уникального селектора)")
                center_x = button_data['x'] + button_data['width'] / 2
                center_y = button_data['y'] + button_data['height'] / 2
                await page.mouse.click(center_x, center_y)

            await page.wait_for_load_state('domcontentloaded', timeout=10000)


            if user_id in self.link_snapshot:
                del self.link_snapshot[user_id]
            if user_id in self.input_snapshot:
                del self.input_snapshot[user_id]
            if user_id in self.clickable_snapshot:
                del self.clickable_snapshot[user_id]

            return page
        else:
            raise ValueError(f"Кнопки под номером {button_index} не существует. Всего кнопок: {len(clickable_info)}")

    async def get_tabs(self, user_id: int) -> list:
        context = await self.get_context(user_id)
        tabs = []
        active_idx = self.active_tab_index.get(user_id, len(context.pages) - 1)

        for i, page in enumerate(context.pages):
            try:
                url = page.url
                title = await page.title()
                is_active = (i == active_idx)

                tabs.append({
                    'index': i + 1,
                    'url': url,
                    'title': title[:50] if title else 'Без заголовка',
                    'is_active': is_active
                })
            except Exception:
                continue

        return tabs

    async def switch_tab(self, user_id: int, tab_index: int) -> Page:
        context = await self.get_context(user_id)
        actual_index = tab_index - 1

        if 0 <= actual_index < len(context.pages):
            page = context.pages[actual_index]
            await page.bring_to_front()

            self.active_tab_index[user_id] = actual_index

            if user_id in self.link_snapshot:
                del self.link_snapshot[user_id]
            if user_id in self.input_snapshot:
                del self.input_snapshot[user_id]
            if user_id in self.clickable_snapshot:
                del self.clickable_snapshot[user_id]

            return page
        else:
            raise ValueError(f"Вкладки под номером {tab_index} не существует. Всего вкладок: {len(context.pages)}")


    async def save_user_tabs(self, user_id: int):
        """Сохраняет URL всех открытых вкладок пользователя"""
        if user_id not in self.contexts:
            return

        context = self.contexts[user_id]
        tabs_data = []

        for page in context.pages:
            try:
                tabs_data.append(page.url)
            except Exception:
                continue

        if tabs_data:
            tabs_file = os.path.join(self.storage_dir, f"user_{user_id}_tabs.json")
            with open(tabs_file, 'w', encoding='utf-8') as f:
                json.dump(tabs_data, f, ensure_ascii=False, indent=2)
            print(f"💾 Сохранены вкладки для пользователя {user_id}: {len(tabs_data)} шт.")


    async def save_all_tabs(self):
        """Сохраняет вкладки всех пользователей"""
        print("💾 Сохранение вкладок всех пользователей...")
        for user_id in list(self.contexts.keys()):
            await self.save_user_tabs(user_id)


    async def load_user_tabs(self, user_id: int):
        """Загружает сохраненные вкладки пользователя"""
        tabs_file = os.path.join(self.storage_dir, f"user_{user_id}_tabs.json")

        if os.path.exists(tabs_file):
            try:
                with open(tabs_file, 'r', encoding='utf-8') as f:
                    tabs_data = json.load(f)

                context = await self.get_context(user_id)

                for i, url in enumerate(tabs_data):
                    if i == 0:
                        if context.pages:
                            await context.pages[0].goto(url, timeout=30000, wait_until='domcontentloaded')
                    else:
                        page = await context.new_page()
                        await page.goto(url, timeout=30000, wait_until='domcontentloaded')

                print(f"✅ Загружены вкладки для пользователя {user_id}: {len(tabs_data)} шт.")
            except Exception as e:
                print(f"⚠️ Ошибка при загрузке вкладок для {user_id}: {e}")

