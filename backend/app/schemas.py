from pydantic import BaseModel, EmailStr, Field


class SignupRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    name: str = Field(min_length=1, max_length=120)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class PredictionRequest(BaseModel):
    innings: int = Field(ge=1)
    over: int = Field(ge=0)
    bucket: str


class ChatRequest(BaseModel):
    text: str = Field(min_length=1, max_length=500)


class AskRequest(BaseModel):
    question: str = Field(min_length=3, max_length=500)
