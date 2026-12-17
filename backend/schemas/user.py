from pydantic import BaseModel, ConfigDict, field_validator

MAX_PASSWORD_BYTES = 72


def validate_username(value: str) -> str:
    if not isinstance(value, str):
        raise ValueError("Username must be a string.")
    cleaned = value.strip()
    if len(cleaned) < 3 or len(cleaned) > 100:
        raise ValueError("Username must be between 3 and 100 characters.")
    return cleaned


def validate_password(value: str) -> str:
    if not isinstance(value, str):
        raise ValueError("Password must be a string.")
    if not value or not value.strip():
        raise ValueError("Password must not be empty.")
    if len(value) < 6:
        raise ValueError("Password must be at least 6 characters.")
    if len(value.encode("utf-8")) > MAX_PASSWORD_BYTES:
        raise ValueError("Password must be at most 72 UTF-8 bytes.")
    return value


class UserCreate(BaseModel):
    username: str
    password: str

    @field_validator("username")
    @classmethod
    def check_username(cls, value: str) -> str:
        return validate_username(value)

    @field_validator("password")
    @classmethod
    def check_password(cls, value: str) -> str:
        return validate_password(value)


class UserResponse(BaseModel):
    id: int
    username: str

    model_config = ConfigDict(from_attributes=True)
