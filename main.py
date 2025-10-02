from wsgiref import headers

from fastapi import FastAPI, Depends, HTTPException, status, Header
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from passlib.context import CryptContext

import secrets
import datetime
import uvicorn
from typing import Annotated, Optional
import os
from dataclasses import dataclass
import logging



# Настройка логирования
logging.basicConfig(level=logging.DEBUG)
logger = logging.getLogger(__name__)

app = FastAPI()

# Конфигурация через переменные окружения (безопасность)
API_KEY = os.getenv("API_KEY", "your_secret_api_key_here")
KEY_EXPIRED_HOURS = int(os.getenv("KEY_EXPIRED_HOURS", "24"))
TOKEN_EXPIRED_HOURS = int(os.getenv("TOKEN_EXPIRED_HOURS", "1"))
API_PREFIX = "/api"
API_SERVER_PREFIX = "/reg"

# Хранилища (в продакшене используйте Redis/БД)
USER_KEYS = {}
SERVER_KEYS = {}
AUTH_TOKENS = {}
USER_DB = {
    "admin": {
        "hashed_password": "$2a$10$KNy3Q22siYbWiQs5TW9X/ukY4wT9BU7Y72tuO0lgCVEWFJkj2ooMa", #secret
        "description": "Главный педик",
        "disabled": False,
        "user_id": 1,
        "position": 1
    },
    "alice": {
        "hashed_password": "$2a$10$fCOpGLLj726/asT3T6YGdOABhvTTAsQYowVEH658y4LVJ7V2.HzDe", #alice123
        "description": "Не главный педик",
        "disabled": False,
        "user_id": 2,
        "position": 0
    }
}
SERVERS_DB = {
    "central": {
        "key": "$2a$10$U6WSNKvy6ImeJAX65meCbOPjOLt9REbF1c97dspHy5yphFyO0ak5K",
        "realname": "Район Хуево-Кукуево",
        "description": "Самый говнотечный район",
        "server_id": 1,
        "disabled": False
    }
}




# Модели данных с валидацией
class AuthRequest(BaseModel):
    username: str = Field(min_length=1, max_length=50)
    password: str = Field(min_length=1)
    device: dict

class AuthServer(BaseModel):
    name: str
    key: str
    host_detail: dict

class AuthTokenRequest(BaseModel):
    device: dict

class LogoutSessions(BaseModel):
    session_keys: list

class AuthResponse(BaseModel):
    access_token: str
    expires_at: datetime.datetime

class SessionResponse(BaseModel):
    user_id: int
    username: str

class DataModel(BaseModel):
    data: dict

class ChangePasswordRequest(BaseModel):
    old_password: str
    new_password: str = Field(min_length=6)

class WebSocketResponse(BaseModel):
    host: dict
    access_token: str

@dataclass
class UserSession:
    user_id: int
    username: str
    expires_at: datetime.datetime
    login_at: datetime.datetime
    last_act_at: datetime.datetime
    device: dict
    session_id: int

@dataclass
class ServerSession:
    server_id: int
    name: str
    realname: str
    description: str
    access_token: str
    expires_at: datetime.datetime
    login_at: datetime.datetime
    host_detail: dict
    session_id: int

# Настройка хеширования паролей
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(plain_password, hashed_password)

def get_password_hash(password: str):
    return pwd_context.hash(password)

def get_user(username: str):
    return USER_DB.get(username)

def get_server(name: str):
    return SERVERS_DB.get(name)

def authenticate_user(username: str, password: str):
    user = get_user(username)
    if not user or not verify_password(password, user["hashed_password"]):
        return None
    return user

def authenticate_server(name: str, key: str):
    server = get_server(name)
    if not server or key != server["key"]:
        return None
    return server

def verify_token(
        token: str,
        storage: dict,
        token_name: str
) -> UserSession:
    """
    Универсальная функция проверки токена в указанном хранилище
    """

    session = storage.get(token)

    if not session:
        logger.warning(f"Invalid {token_name} attempt: {token[:8]}...")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Invalid {token_name}"
        )

    if datetime.datetime.now() > session.expires_at:
        # Автоматически очищаем просроченный токен
        del storage[token]
        logger.info(f"Expired {token_name} removed: {token[:8]}...")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"{token_name.capitalize()} expired"
        )

    # Обновляем время последней активности
    session.last_act_at = datetime.datetime.now()
    return session


def verify_user_key(user_key: Annotated[str, Header(alias="user-key")]) -> UserSession:
    """Проверяет пользовательский ключ"""
    return verify_token(user_key, USER_KEYS, "user key")


def verify_auth_token(auth_token: Annotated[str, Header(alias="auth-token")]) -> UserSession:
    """Проверяет токен авторизации"""
    return verify_token(auth_token, AUTH_TOKENS, "auth token")

# Зависимость для проверки постоянного API-ключа из заголовка
def verify_api_key(api_key: Annotated[str, Header(alias="api-key")]):
    """Проверяет АПИ ключ """
    if api_key != API_KEY:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid API key"
        )
    return True

def verify_server_key(server_key: Annotated[str, Header(alias="server-key")]):
    return verify_token(server_key, SERVER_KEYS, "server key")

# Зависимости для получения значений токенов
def get_user_key(user_key: Annotated[str, Header(alias="user-key")]) -> str:
    return user_key


def get_auth_token(auth_token: Annotated[str, Header(alias="auth-token")]) -> str:
    return auth_token


def get_current_session(
        user_key: Annotated[str, Header(alias="user-key")],
        token_type: str = "user"
) -> UserSession:
    storage = USER_KEYS if token_type == "user" else AUTH_TOKENS
    session = storage.get(user_key)

    if not session:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token"
        )

    if datetime.datetime.now() > session.expires_at:
        del storage[user_key]
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token expired"
        )

    # Обновляем время последней активности
    session.last_act_at = datetime.datetime.now()
    return session


# Фоновая задача для очистки просроченных сессий
def cleanup_expired_sessions():
    now = datetime.datetime.now()
    for storage in [USER_KEYS, AUTH_TOKENS]:
        expired_keys = [
            key for key, session in storage.items()
            if session.expires_at < now
        ]
        for key in expired_keys:
            del storage[key]


# Эндпоинты
@app.post(f"{API_PREFIX}{API_SERVER_PREFIX}/auth", response_model=AuthResponse)
async def auth_server(
        auth_data: AuthServer,
        api_key_valid: bool = Depends(verify_api_key)
):
    server = authenticate_server(auth_data.name, auth_data.key)
    if not server:
        logger.warning(f"Failed login attempt for server: {auth_data.name}")
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"incorrect name or key"
        )
    if server["disabled"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Server disabled"
        )
    server_key = secrets.token_urlsafe(32)
    expires_at = datetime.datetime.now() + datetime.timedelta(hours=KEY_EXPIRED_HOURS)

    SERVER_KEYS[server_key] = ServerSession(
        server_id=server["server_id"],
        name=auth_data.name,
        realname= server["realname"],
        description= server["description"],
        expires_at=expires_at,
        login_at=datetime.datetime.now(),
        host_detail=auth_data.host_detail,
        access_token=server["key"],
        session_id=int(datetime.datetime.now().strftime('%f'))
    )
    logger.info(f"Server {auth_data.name} authenticated successfully")
    return AuthResponse(access_token=server_key, expires_at=expires_at)

@app.post(f"{API_PREFIX}{API_SERVER_PREFIX}/check_session", response_model=SessionResponse)
async def check_session(
        data: DataModel,
        api_key_valid: bool = Depends(verify_api_key),
        server_session: ServerSession = Depends(verify_server_key)
):
    session = data.data["session"]
    if session in USER_KEYS and USER_KEYS[session].expires_at < datetime.datetime.now():
        return SessionResponse(username=USER_KEYS[session]["username"],user_id=USER_KEYS[session]["user_id"])
    else:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Session not found"
        )

@app.get(f"{API_PREFIX}/get_servers", response_model=DataModel)
async def get_servers(
        api_key_valid: bool = Depends(verify_api_key),
        session: UserSession = Depends(verify_user_key)
):
    data = {}
    for key in SERVER_KEYS:
        temp = SERVER_KEYS[key]
        data[temp.session_id] = {
            "name": temp.name,
            "description": temp.description,
            "login_at": temp.login_at,
            "serer_id": temp.server_id,
            "host_detail": temp.host_detail
        }

    return DataModel(data=data)



@app.post(f"{API_PREFIX}/auth", response_model=AuthResponse)
async def authenticate(
        auth_data: AuthRequest,
        api_key_valid: bool = Depends(verify_api_key)
):
    user = authenticate_user(auth_data.username, auth_data.password)
    if not user:
        logger.warning(f"Failed login attempt for user: {auth_data.username}")
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Incorrect username or password"
        )

    if user["disabled"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account disabled"
        )

    user_key = secrets.token_urlsafe(32)
    expires_at = datetime.datetime.now() + datetime.timedelta(hours=KEY_EXPIRED_HOURS)

    USER_KEYS[user_key] = UserSession(
        user_id=user["user_id"],
        username=auth_data.username,
        expires_at=expires_at,
        login_at=datetime.datetime.now(),
        last_act_at=datetime.datetime.now(),
        device=auth_data.device,
        session_id=int(datetime.datetime.now() .strftime('%f'))
    )

    logger.info(f"User {auth_data.username} authenticated successfully")
    return AuthResponse(access_token=user_key, expires_at=expires_at)


@app.post(f"{API_PREFIX}/auth_by_token", response_model=AuthResponse)
async def authenticate_by_token(
        auth_data: AuthTokenRequest,
        api_key_valid: bool = Depends(verify_api_key),
        auth_session: UserSession = Depends(verify_auth_token),
        auth_token: str = Depends(get_auth_token)
):
    """
    Аутентификация по токену с получением пользовательского ключа
    Токен удаляется после использования (одноразовый)
    """
    # Удаляем использованный токен
    del AUTH_TOKENS[auth_token]
    logger.info(f"Auth token used and removed for user: {auth_session.username}")

    # Генерируем новый пользовательский ключ
    user_key = secrets.token_urlsafe(32)
    expires_at = datetime.datetime.now() + datetime.timedelta(hours=KEY_EXPIRED_HOURS)
    now = datetime.datetime.now()

    # Создаем новую сессию пользователя
    USER_KEYS[user_key] = UserSession(
        user_id=auth_session.user_id,
        username=auth_session.username,
        expires_at=expires_at,
        login_at=now,
        last_act_at=now,
        device=auth_data.device,
        session_id=int(datetime.datetime.now().strftime('%f'))
    )

    logger.info(f"User {auth_session.username} authenticated via token")
    return AuthResponse(access_token=user_key, expires_at=expires_at)



@app.get(f"{API_PREFIX}/get_auth_token", response_model=AuthResponse)
async def create_auth_token(
        session: UserSession = Depends(verify_user_key),
        api_key_valid: bool = Depends(verify_api_key)
):
    auth_token = secrets.token_urlsafe(32)
    expires_at = datetime.datetime.now() + datetime.timedelta(hours=TOKEN_EXPIRED_HOURS)

    AUTH_TOKENS[auth_token] = UserSession(
        user_id=session.user_id,
        username=session.username,
        expires_at=expires_at,
        login_at=session.login_at,
        last_act_at=datetime.datetime.now(),
        device=session.device,
        session_id=session.session_id
    )

    return AuthResponse(access_token=auth_token, expires_at=expires_at)


@app.get(f"{API_PREFIX}/reg_connect/"+"{reg_id}", response_model=WebSocketResponse)
async def reg_connect(
        reg_id: str,
        session: UserSession = Depends(verify_user_key),
        api_key_valid: bool = Depends(verify_api_key),
        user_key = Depends(get_user_key)
):
    session_list = {}
    for key, value in SERVER_KEYS.items():
        session_list[str(value.session_id)] = key
    if reg_id not in session_list:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Invalid session id: {reg_id}"
        )
    Data = SERVER_KEYS[session_list[reg_id]]

    return WebSocketResponse(host=Data.host_detail, access_token=Data.access_token)


@app.post(f"{API_PREFIX}/refresh_token", response_model=AuthResponse)
async def refresh_token(
        session: UserSession =Depends(verify_user_key),
        api_key_valid: bool = Depends(verify_api_key),
        user_key = Depends(get_user_key)
):

    expires_at = datetime.datetime.now() + datetime.timedelta(hours=KEY_EXPIRED_HOURS)
    session.expires_at = expires_at
    session.last_act_at = datetime.datetime.now()

    return AuthResponse(access_token=user_key, expires_at=expires_at)


@app.get(f"{API_PREFIX}/user_info", response_model=DataModel)
async def get_user_info(
        session: UserSession = Depends(verify_user_key),
        api_key_valid: bool = Depends(verify_api_key)
):
    user_data = {
        "user_id": session.user_id,
        "username": session.username,
        "login_at": session.login_at,
        "last_activity": session.last_act_at,
        "session_id": session.session_id
    }
    return DataModel(data=user_data)

@app.get(f"{API_PREFIX}/user_sessions", response_model=DataModel)
async def get_sessions_info(
        session: UserSession = Depends(verify_user_key),
        api_key_valid: bool = Depends(verify_api_key),
):
    data = {}
    session_list = [key for key, value in USER_KEYS.items() if value.user_id == session.user_id]
    for key in session_list:
        temp = USER_KEYS[key]
        data[temp.session_id] = {
            "user_id": temp.user_id,
            "username": temp.username,
            "login_at": temp.login_at,
            "last_activity": temp.last_act_at
        }

    return DataModel(data=data)

@app.post(f"{API_PREFIX}/change_password")
async def change_password(
        change_data: ChangePasswordRequest,
        session: UserSession = Depends(verify_user_key),
        api_key_valid: bool = Depends(verify_api_key)
):
    user = get_user(session.username)
    if not verify_password(change_data.old_password, user["hashed_password"]):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Incorrect current password"
        )

    USER_DB[session.username]["hashed_password"] = get_password_hash(change_data.new_password)

    # Инвалидация всех сессий пользователя
    for key, sess in list(USER_KEYS.items()):
        if sess.user_id == session.user_id:
            del USER_KEYS[key]

    return {"detail": "Password changed successfully"}


@app.get(f"{API_PREFIX}{API_SERVER_PREFIX}/logout")
async def logout_servert(
        api_key_valid: bool = Depends(verify_api_key),
        session: UserSession =Depends(verify_user_key),
        user_key: str = Depends(get_user_key)
):
    del USER_KEYS[user_key]
    return {"detail": "Logged out successfully"}

@app.get(f"{API_PREFIX}/logout")
async def logout(
        api_key_valid: bool = Depends(verify_api_key),
        session: UserSession =Depends(verify_user_key),
        user_key: str = Depends(get_user_key)
):

    del USER_KEYS[user_key]
    return {"detail": "Logged out successfully"}

@app.post(f"{API_PREFIX}/logout_sessions")
async def logout_sessions(
        sessions_keys = LogoutSessions,
        api_key_valid: bool = Depends(verify_api_key),
        session: UserSession = Depends(verify_user_key),
):
    user_id = session.user_id
    sessions_keys = sessions_keys.session_keys

    keys_to_remove = [key for key, value in USER_KEYS.items() if value.session_id in sessions_keys]
    for key in keys_to_remove:
        del USER_KEYS[key]
    return {"detail": f"Logged out ({', '.join(sessions_keys)}) successfully"}


@app.get(f"{API_PREFIX}/logout_all")
async def logoutall(
        api_key_valid: bool = Depends(verify_api_key),
        session: UserSession = Depends(verify_user_key),
):
    user_id = session.user_id

    counetr = 0
    keys_to_remove = [key for key, value in USER_KEYS.items() if value.user_id == user_id]
    for key in keys_to_remove:
        del USER_KEYS[key]
        counetr += 1
    return {"detail": f"Logged out ({counetr})successfully"}

# Новый эндпоинт для администрирования
@app.get(f"{API_PREFIX}/admin/sessions")
async def get_active_sessions(
        api_key_valid: bool = Depends(verify_api_key),
        session: UserSession = Depends(verify_user_key)
):
    if session.username != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin access required"
        )
    return {
        "user_sessions": USER_KEYS,
        "auth_tokens": AUTH_TOKENS
    }


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000, log_level="debug")