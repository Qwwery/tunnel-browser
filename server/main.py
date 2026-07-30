import asyncio
import signal
import sys
import atexit
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from contextlib import asynccontextmanager
from server.browser_manager import BrowserManager
import uvicorn
import traceback


browser_manager = BrowserManager()
cookies_saved = False

@asynccontextmanager
async def lifespan(app: FastAPI):
    print("Запуск браузера...")
    await browser_manager.start()

    yield

    print(f"\n⚠️ Получен сигнал {sig.name}. Сохраняем куки...")
    await browser_manager.save_all_cookies()
    print("✅ Куки сохранены. Завершаем работу...")
    sys.exit(0)
    await browser_manager.stop()


async def shutdown_handler(sig, loop):
    print(f"\n⚠️ Получен сигнал {sig.name}. Сохраняем куки...")
    await browser_manager.save_all_cookies()
    print("✅ Куки сохранены. Завершаем работу...")
    sys.exit(0)


def sync_shutdown_handler(signum=None, frame=None):
    """Синхронный обработчик сигналов для Windows и Unix"""
    global cookies_saved
    if cookies_saved:
        return

    print(f"\n⚠️ Получен сигнал остановки. Сохраняем куки...")
    cookies_saved = True

    try:

        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        loop.run_until_complete(browser_manager.save_all_cookies())
        loop.close()
        print("✅ Куки сохранены.")
    except Exception as e:
        print(f"❌ Ошибка при сохранении куки: {e}")

    sys.exit(0)


atexit.register(sync_shutdown_handler)

try:

    signal.signal(signal.SIGINT, sync_shutdown_handler)
    if hasattr(signal, 'SIGBREAK'):
        signal.signal(signal.SIGBREAK, sync_shutdown_handler)
    else:
        signal.signal(signal.SIGTERM, sync_shutdown_handler)
except (ValueError, OSError) as e:
    print(f"⚠️ Не удалось зарегистрировать обработчик сигналов: {e}")
    print("   Куки всё равно будут сохранены при нормальном выходе (atexit)")


app = FastAPI(lifespan=lifespan)


class NavigateRequest(BaseModel):
    user_id: int
    url: str
    new_tab: bool = False


class GoLinkRequest(BaseModel):
    user_id: int
    link_index: int


class InputRequest(BaseModel):
    user_id: int
    input_index: int
    text: str


class ClickRequest(BaseModel):
    user_id: int
    search_text: str


class UpdateRequest(BaseModel):
    user_id: int


class ClickByIndexRequest(BaseModel):
    user_id: int
    button_index: int


class ToolsRequest(BaseModel):
    user_id: int


class TabSwitchRequest(BaseModel):
    user_id: int
    tab_index: int


async def update_page(user_id, url=None, new_tab=False, page=None):
    if not page:
        if new_tab:
            page = await browser_manager.open_new_tab(user_id, url)
        else:
            page = await browser_manager.navigate_current(user_id, url)


    screenshot_b64 = await browser_manager.screenshot_base64(user_id, page)
    links = await browser_manager.links(user_id, page)
    textarea = await browser_manager.get_inputs(user_id, page)

    return {
        'screenshot_base64': screenshot_b64,
        'links': links,
        'textarea': textarea
    }


@app.post('/ask')
async def handle_ask(request: NavigateRequest):
    try:
        print(f"[{request.user_id}] запрос {request.url} (новая вкладка: {request.new_tab})")
        result = await update_page(request.user_id, request.url, request.new_tab)
        return result

    except Exception as e:
        print(f'Ошибка в ask')
        traceback.print_exc()
        return {
            'error': str(e)
        }


@app.post('/link')
async def handle_link(request: GoLinkRequest):
    try:
        print(f"[{request.user_id}] линкуется на {request.link_index} ({request.link_index-1})")
        url = browser_manager.link_snapshot[request.user_id][request.link_index - 1]
        result = await update_page(request.user_id, url)
        return result


    except Exception as e:
        print(f'Ошибка в link')
        traceback.print_exc()
        return {
            'error': str(e)
        }


@app.post('/input')
async def handle_input(request: InputRequest):
    try:
        print(f"[{request.user_id}] заполняет {request.input_index} -> {request.text}")
        result = await browser_manager.fill_input(request.user_id, request.input_index, request.text)
        page = await browser_manager.get_active_page(request.user_id)
        return result


    except Exception as e:
        print(f'Ошибка в input')
        traceback.print_exc()
        return {
            'error': str(e)
        }


@app.post('/click')
async def handle_click(request: ClickRequest):
    try:
        print(f"[{request.user_id}] Клик по элементу: '{request.search_text}'")
        page = await browser_manager.click_by_text(request.user_id, request.search_text)

        screenshot_base64 = await browser_manager.screenshot_base64(request.user_id, page)
        return {
            'status': 'success',
            'screenshot_base64': screenshot_base64,
            'current_url': page.url
        }
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))


@app.post('/buttons')
async def handle_buttons(request: NavigateRequest):
    try:
        print(f"[{request.user_id}] Запрос списка кнопок")
        screenshot_base64, clickable_boxes = await browser_manager.get_clickable_screenshot_base64(request.user_id)
        page = await browser_manager.get_active_page(request.user_id)

        info = {
            'status': 'success',
            'screenshot_base64': screenshot_base64,
            'buttons_count': len(clickable_boxes),
            'links': await browser_manager.links(request.user_id, page),
            'textarea': await browser_manager.get_inputs(request.user_id, page)
        }
        return info
    except Exception as e:
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))


@app.post('/update_info')
async def handle_update(request: UpdateRequest):
    return await update_page(request.user_id, page=await browser_manager.get_active_page(request.user_id))


@app.post('/click_index')
async def handle_click_index(request: ClickByIndexRequest):
    try:
        print(f"[{request.user_id}] Клик по кнопке №{request.button_index}")
        page = await browser_manager.click_by_index(request.user_id, request.button_index)

        screenshot_base64 = await browser_manager.screenshot_base64(request.user_id, page)
        return {
            'status': 'success',
            'screenshot_base64': screenshot_base64,
            'current_url': page.url
        }
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))


@app.post('/back')
async def handle_back(request: ToolsRequest):
    try:
        print(f"[{request.user_id}] переход назад")
        page = await browser_manager.go_back(request.user_id)
        screenshot_base64 = await browser_manager.screenshot_base64(request.user_id, page)
        return {
            'status': 'success',
            'screenshot_base64': screenshot_base64,
            'current_url': page.url
        }
    except Exception as e:
        print(f'❌ ОШИБКА В /back:')
        traceback.print_exc()
        return {'error': str(e)}


@app.post('/forward')
async def handle_forward(request: ToolsRequest):
    try:
        print(f"[{request.user_id}] переход вперед")
        page = await browser_manager.go_forward(request.user_id)
        screenshot_base64 = await browser_manager.screenshot_base64(request.user_id, page)
        return {
            'status': 'success',
            'screenshot_base64': screenshot_base64,
            'current_url': page.url
        }
    except Exception as e:
        print(f'❌ ОШИБКА В /forward:')
        traceback.print_exc()
        return {'error': str(e)}


@app.post('/enter')
async def handle_enter(request: ToolsRequest):
    try:
        print(f"[{request.user_id}] нажатие Enter")
        page = await browser_manager.press_enter(request.user_id)
        screenshot_base64 = await browser_manager.screenshot_base64(request.user_id, page)
        return {
            'status': 'success',
            'screenshot_base64': screenshot_base64,
            'current_url': page.url
        }
    except Exception as e:
        print(f'❌ ОШИБКА В /enter:')
        traceback.print_exc()
        return {'error': str(e)}


@app.post('/save_cookies')
async def handle_save_cookies(request: UpdateRequest):
    try:
        print(f"[{request.user_id}] Сохранение куки...")
        await browser_manager.save_user_cookies(request.user_id)
        return {'status': 'success', 'message': 'Куки сохранены'}
    except Exception as e:
        traceback.print_exc()
        return {'error': str(e)}


@app.post('/tabs')
async def handle_tabs(request: UpdateRequest):
    try:
        print(f"[{request.user_id}] Запрос списка вкладок")
        tabs = await browser_manager.get_tabs(request.user_id)


        screenshot_b64 = await browser_manager.screenshot_base64(request.user_id)

        return {
            'status': 'success',
            'screenshot_base64': screenshot_b64,
            'tabs': tabs
        }
    except Exception as e:
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))


@app.post('/tab')
async def handle_tab_switch(request: TabSwitchRequest):
    try:
        print(f"[{request.user_id}] Переключение на вкладку №{request.tab_index}")
        page = await browser_manager.switch_tab(request.user_id, request.tab_index)

        screenshot_b64 = await browser_manager.screenshot_base64(request.user_id)
        links = await browser_manager.links(request.user_id, page)
        textarea = await browser_manager.get_inputs(request.user_id, page)

        return {
            'status': 'success',
            'screenshot_base64': screenshot_b64,
            'links': links,
            'textarea': textarea,
            'current_url': page.url
        }
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))


if __name__ == '__main__':
    uvicorn.run(app, port=5000, host='127.0.0.1')