from fastapi import FastAPI
from pydantic import BaseModel, Field

app = FastAPI(title="Sample User API", version="1.0.0")


class UserCreate(BaseModel):
    username: str = Field(..., min_length=3)
    age: int = Field(..., ge=0)


@app.post("/users", status_code=201)
def create_user(user: UserCreate):
    # Intentional bug: dividing by age causes a 500 error when age == 0
    risk_score = round(100 / user.age, 2)
    return {
        "id": 101,
        "username": user.username,
        "age": user.age,
        "risk_score": risk_score,
    }