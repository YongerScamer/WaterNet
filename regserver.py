from pydantic import BaseModel, Field
import datetime
import requests
import uvicorn
from contextlib import asynccontextmanager
import os
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, BackgroundTasks, HTTPException, Header, status
from typing import Dict, List, Any, Optional, Annotated
import asyncio
import json
import uuid
import datetime
import logging



BASE_URL = "http://localhost:8000/api/reg"
KEY = os.getenv("KEY", "$2a$10$U6WSNKvy6ImeJAX65meCbOPjOLt9REbF1c97dspHy5yphFyO0ak5K")
API_KEY = "your_secret_api_key_here"
SERVER_KEY = ""
NAME = "central"
HOST = "localhost"
PORT = 8001


def connect():
    # Подготовка данных для запроса
    auth_data = {
        "name": NAME,
        "key": KEY,
        "host_detail": {
            "IP": HOST,
            "port": PORT,
        }
    }

    headers = {
        "api-key": API_KEY,
        "Content-Type": "application/json"
    }

    try:
        # Отправка запроса на аутентификацию
        response = requests.post(
            f"{BASE_URL}/auth",
            headers=headers,
            json=auth_data
        )
        return {"code": response.status_code, "data": response.json()}
    except requests.exceptions.RequestException as e:
        return None


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    global SERVER_KEY
    print("Сервер запускается, попытка подключения")
    connected = False
    attempts = 0
    while not connected:
        status = connect()
        attempts += 5
        if status is None:
            print(F"Ошибка подключения ({attempts})")
            await asyncio.sleep(1)
        elif status["code"] == 200:
            print(status)
            SERVER_KEY = status["data"]["access_token"]
            connected = True
            print("Подключение установлено!")
        else:
            print(status["code"], status["data"])
            await asyncio.sleep(1)
        if attempts == 1:
            print("Не удалось подключиться")
            await exit_app()
            break

    # Регистрируем обработчики сообщений
    websocket_manager.add_message_handler(echo_handler)
    websocket_manager.add_message_handler(broadcast_handler)

    # Запускаем фоновые задачи
    websocket_manager.start_background_task(periodic_status_updates())

    logger.info("WebSocket менеджер инициализирован")


    yield
    # Корректно закрываем все соединения при выключении
    for client_id in list(websocket_manager.active_connections.keys()):
        websocket_manager.disconnect(client_id)

    # Отменяем все фоновые задачи
    for task in websocket_manager.background_tasks:
        task.cancel()

    logger.info("WebSocket менеджер остановлен")


    # Shutdown
    print("Сервер останавливается")

async def exit_app():
    loop = asyncio.get_running_loop()
    loop.stop()

app = FastAPI(lifespan=lifespan)
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class WebSocketManager:
    def __init__(self):
        self.active_connections: Dict[str, WebSocket] = {}
        self.message_handlers: List[Any] = []
        self.background_tasks: List[asyncio.Task] = []

    async def connect(self, websocket: WebSocket, client_id: str = None):
        """Принять подключение и зарегистрировать клиента"""
        print("Кто-то коннектится")
        if client_id is None:
            client_id = str(uuid.uuid4())

        await websocket.accept()
        self.active_connections[client_id] = websocket
        logger.info(f"Клиент {client_id} подключен. Всего подключений: {len(self.active_connections)}")

        return client_id

    def disconnect(self, client_id: str):
        """Отключить клиента"""
        if client_id in self.active_connections:
            del self.active_connections[client_id]
            logger.info(f"Клиент {client_id} отключен. Осталось подключений: {len(self.active_connections)}")

    async def send_to_client(self, client_id: str, message: Any):
        """Отправить сообщение конкретному клиенту"""
        if client_id in self.active_connections:
            try:
                if isinstance(message, (dict, list)):
                    await self.active_connections[client_id].send_json(message)
                else:
                    await self.active_connections[client_id].send_text(str(message))
            except Exception as e:
                logger.error(f"Ошибка отправки клиенту {client_id}: {e}")
                self.disconnect(client_id)

    async def broadcast(self, message: Any):
        """Отправить сообщение всем подключенным клиентам"""
        disconnected_clients = []

        for client_id, websocket in self.active_connections.items():
            try:
                if isinstance(message, (dict, list)):
                    await websocket.send_json(message)
                else:
                    await websocket.send_text(str(message))
            except Exception as e:
                logger.error(f"Ошибка отправки клиенту {client_id}: {e}")
                disconnected_clients.append(client_id)

        # Удаляем отключенных клиентов
        for client_id in disconnected_clients:
            self.disconnect(client_id)

    def add_message_handler(self, handler):
        """Добавить обработчик входящих сообщений"""
        self.message_handlers.append(handler)

    async def process_message(self, client_id: str, message: str):
        """Обработать входящее сообщение через все зарегистрированные обработчики"""
        processed_data = {
            "client_id": client_id,
            "original_message": message,
            "timestamp": datetime.datetime.now()
        }

        try:
            # Пытаемся распарсить JSON
            parsed_message = json.loads(message)
            processed_data["parsed_message"] = parsed_message
        except json.JSONDecodeError:
            processed_data["parsed_message"] = None

        # Вызываем все зарегистрированные обработчики
        for handler in self.message_handlers:
            try:
                result = await handler(client_id, processed_data)
                if result:
                    processed_data.update(result)
            except Exception as e:
                logger.error(f"Ошибка в обработчике {handler.__name__}: {e}")

        return processed_data

    def start_background_task(self, coro):
        """Запустить фоновую задачу"""
        task = asyncio.create_task(coro)
        self.background_tasks.append(task)
        return task


# Глобальный экземпляр менеджера WebSocket
websocket_manager = WebSocketManager()

def verify_api_key(api_key: Annotated[str, Header(alias="api-key")]):
    """Проверяет АПИ ключ """
    if api_key != API_KEY:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid API key"
        )
    return True

def verify_user_key(user_key: Annotated[str, Header(alias="user-key")]):
    """Проверяет пользовательский ключ"""
    # Подготовка данных для запроса
    headers = {
        "api-key": API_KEY,
        "server_key": SERVER_KEY
    }
    Data = {"session": user_key}
    try:
        # Отправка запроса на аутентификацию
        response = requests.post(
            f"{BASE_URL}/auth",
            headers=headers,
            json=Data
        )
        if response.status_code == 200:
            return True
        return False
    except requests.exceptions.RequestException as e:
        return False


@app.get("/ping")
async def ping():
    print("pong")
    return {"ping": "pong"}

# WebSocket эндпойнт
@app.websocket("/ws/{client_id}")
async def websocket_endpoint(
        websocket: WebSocket,
        client_id: str):
    print(1)
    client_id = await websocket_manager.connect(websocket, client_id)
    print(2)
    try:
        while True:
            # Ожидаем сообщение от клиента
            data = await websocket.receive_text()

            # Обрабатываем сообщение в фоне
            asyncio.create_task(
                websocket_manager.process_message(client_id, data)
            )

    except WebSocketDisconnect:
        websocket_manager.disconnect(client_id)
    except Exception as e:
        print(f"ERROR {e}")


# Пример обработчиков сообщений
async def echo_handler(client_id: str, data: dict):
    """Пример обработчика: эхо-ответ"""
    response = {
        "type": "echo",
        "echo": data.get("original_message"),
        "processed_at": datetime.utcnow().isoformat()
    }
    await websocket_manager.send_to_client(client_id, response)
    return {"echo_processed": True}


async def broadcast_handler(client_id: str, data: dict):
    """Пример обработчика: трансляция сообщения всем клиентам"""
    if data.get("parsed_message", {}).get("broadcast"):
        broadcast_msg = {
            "type": "broadcast",
            "from": client_id,
            "message": data["parsed_message"]["message"],
            "timestamp": datetime.utcnow().isoformat()
        }
        await websocket_manager.broadcast(broadcast_msg)
        return {"broadcast_sent": True}
    return None


# Фоновая задача для периодической отправки данных
async def periodic_status_updates():
    """Фоновая задача для отправки статусных обновлений"""
    while True:
        try:
            status_update = {
                "type": "system_status",
                "active_connections": len(websocket_manager.active_connections),
                "timestamp": datetime.datetime.now(),
                "message": "Система работает нормально"
            }
            await websocket_manager.broadcast(status_update)
            await asyncio.sleep(30)  # Отправляем каждые 30 секунд
        except Exception as e:
            logger.error(f"Ошибка в periodic_status_updates: {e}")
            await asyncio.sleep(10)


# API эндпойнты для отправки сообщений из других частей приложения
@app.post("/broadcast")
async def broadcast_message(message: dict):
    """API эндпойнт для трансляции сообщения всем клиентам"""
    await websocket_manager.broadcast({
        "type": "admin_broadcast",
        "message": message,
        "timestamp": datetime.utcnow().isoformat()
    })
    return {"status": "Сообщение отправлено всем клиентам"}


@app.post("/send/{client_id}")
async def send_to_client(client_id: str, message: dict):
    """API эндпойнт для отправки сообщения конкретному клиенту"""
    await websocket_manager.send_to_client(client_id, {
        "type": "direct_message",
        "message": message,
        "timestamp": datetime.utcnow().isoformat()
    })
    return {"status": f"Сообщение отправлено клиенту {client_id}"}


@app.get("/clients")
async def get_connected_clients():
    """Получить список подключенных клиентов"""
    return {
        "active_clients": list(websocket_manager.active_connections.keys()),
        "total_connections": len(websocket_manager.active_connections)
    }


# Пример использования из других частей кода
class DataProcessor:
    """Пример класса, который может отправлять данные через WebSocket"""

    def __init__(self, ws_manager: WebSocketManager):
        self.ws_manager = ws_manager

    async def process_and_send(self, data: Any, client_id: str = None):
        """Обработать данные и отправить результат"""
        # Какая-то обработка данных
        processed_data = {
            "type": "processed_data",
            "data": f"Обработанные данные: {data}",
            "timestamp": datetime.utcnow().isoformat()
        }

        if client_id:
            # Отправить конкретному клиенту
            await self.ws_manager.send_to_client(client_id, processed_data)
        else:
            # Трансляция всем клиентам
            await self.ws_manager.broadcast(processed_data)

        return processed_data


# Глобальный экземпляр процессора данных
data_processor = DataProcessor(websocket_manager)


@app.post("/process-data")
async def process_data_endpoint(data: dict, client_id: str = None):
    """Эндпойнт для обработки данных и отправки через WebSocket"""
    result = await data_processor.process_and_send(data, client_id)
    return {"status": "Данные обработаны и отправлены", "result": result}



if __name__ == "__main__":
    uvicorn.run(app, host=HOST, port=PORT, log_level="info")