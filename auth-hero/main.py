main_py_code = '''import os
import json
import hashlib
from datetime import datetime, timedelta, timezone
from typing import Literal, Optional
import jwt
import redis
from fastapi import FastAPI, HTTPException, Header, Depends
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import create_engine, Column, Integer, String, ForeignKey
from sqlalchemy.orm import declarative_base, sessionmaker

DATABASE_URL = os.getenv("DATABASE_URL")
REDIS_URL = os.getenv("REDIS_URL")
JWT_SECRET = "qa-arena-super-secret-key-2026"
JWT_ALGORITHM = "HS256"

engine = create_engine(DATABASE_URL)
SessionLocal = sessionmaker(bind=engine)
Base = declarative_base()
r = redis.from_url(REDIS_URL, decode_responses=True)


class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True, index=True)
    username = Column(String, unique=True, index=True)
    password_hash = Column(String)


class Hero(Base):
    __tablename__ = "heroes"
    id = Column(Integer, primary_key=True, index=True)
    owner_id = Column(Integer, ForeignKey("users.id"))
    nickname = Column(String, unique=True, index=True)
    hero_class = Column(String)
    hp = Column(Integer, default=100)
    credits = Column(Integer, default=500)


class Equipment(Base):
    __tablename__ = "equipment"
    id = Column(Integer, primary_key=True, index=True)
    hero_id = Column(Integer, ForeignKey("heroes.id", ondelete="CASCADE"))
    slot = Column(String)
    item_name = Column(String)
    armor_bonus = Column(Integer)


Base.metadata.create_all(bind=engine)

app = FastAPI(title="QA Arena: Auth & Hero Service", version="1.3.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def hash_password(password: str) -> str:
    return hashlib.sha256(password.encode()).hexdigest()


def create_token(user_id: int, username: str) -> str:
    payload = {
        "user_id": user_id,
        "username": username,
        "exp": datetime.now(timezone.utc) + timedelta(hours=2),
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)


def get_current_user(authorization: Optional[str] = Header(None)) -> dict:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing or invalid Authorization header")
    token = authorization.split(" ", 1)[1]
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        return payload
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Token expired")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid token")


class UserAuth(BaseModel):
    username: str = Field(..., min_length=3, max_length=20)
    password: str = Field(..., min_length=4, max_length=30)


class HeroCreate(BaseModel):
    nickname: str = Field(..., min_length=3, max_length=15)
    hero_class: Literal["warrior", "rogue", "mage"]

    @field_validator("nickname")
    @classmethod
    def strip_and_validate_nickname(cls, v: str) -> str:
        cleaned = v.strip()
        if len(cleaned) < 3:
            raise ValueError("Nickname must contain at least 3 non-space characters")
        return cleaned


class HeroUpdate(BaseModel):
    nickname: str = Field(..., min_length=3, max_length=15)

    @field_validator("nickname")
    @classmethod
    def strip_and_validate_nickname(cls, v: str) -> str:
        cleaned = v.strip()
        if len(cleaned) < 3:
            raise ValueError("Nickname must contain at least 3 non-space characters")
        return cleaned


class EquipItem(BaseModel):
    slot: Literal["head", "chest", "weapon", "legs"]
    item_name: str = Field(..., min_length=2, max_length=30)
    armor_bonus: int = Field(..., ge=0)


@app.post("/auth/register", status_code=201)
def register(data: UserAuth):
    db = SessionLocal()
    if db.query(User).filter(User.username == data.username).first():
        db.close()
        raise HTTPException(status_code=400, detail="Username already registered")
    user = User(username=data.username, password_hash=hash_password(data.password))
    db.add(user)
    db.commit()
    db.refresh(user)
    db.close()
    return {"id": user.id, "username": user.username}


@app.post("/auth/login")
def login(data: UserAuth):
    db = SessionLocal()
    user = db.query(User).filter(User.username == data.username).first()
    if not user or user.password_hash != hash_password(data.password):
        db.close()
        raise HTTPException(status_code=401, detail="Invalid username or password")
    token = create_token(user.id, user.username)
    db.close()
    return {"access_token": token, "token_type": "bearer", "user_id": user.id}


@app.get("/auth/me")
def get_me(current_user: dict = Depends(get_current_user)):
    return {"user_id": current_user["user_id"], "username": current_user["username"]}


@app.delete("/auth/users/{user_id}")
def delete_user(user_id: int, current_user: dict = Depends(get_current_user)):
    db = SessionLocal()
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        db.close()
        raise HTTPException(status_code=404, detail="User not found")
    if user.id != current_user["user_id"]:
        db.close()
        raise HTTPException(status_code=403, detail="Cannot delete another user")
    user_heroes = db.query(Hero).filter(Hero.owner_id == user_id).all()
    for h in user_heroes:
        db.query(Equipment).filter(Equipment.hero_id == h.id).delete()
        r.delete(f"hero_session:{h.id}")
        db.delete(h)
    db.delete(user)
    db.commit()
    db.close()
    return {"status": "deleted", "user_id": user_id}


@app.post("/heroes", status_code=201)
def create_hero(data: HeroCreate, current_user: dict = Depends(get_current_user)):
    db = SessionLocal()
    if db.query(Hero).filter(Hero.nickname == data.nickname).first():
        db.close()
        raise HTTPException(status_code=400, detail="Nickname already taken")
    hero = Hero(owner_id=current_user["user_id"], nickname=data.nickname, hero_class=data.hero_class)
    db.add(hero)
    db.commit()
    db.refresh(hero)
    r.setex(f"hero_session:{hero.id}", 300, json.dumps({"nickname": hero.nickname, "status": "online"}))
    db.close()
    return {
        "id": hero.id,
        "owner_id": hero.owner_id,
        "nickname": hero.nickname,
        "hero_class": hero.hero_class,
        "hp": hero.hp,
        "credits": hero.credits,
    }


@app.get("/heroes")
def list_heroes(current_user: dict = Depends(get_current_user)):
    db = SessionLocal()
    heroes = db.query(Hero).all()
    db.close()
    return [
        {
            "id": h.id,
            "owner_id": h.owner_id,
            "nickname": h.nickname,
            "hero_class": h.hero_class,
            "hp": h.hp,
            "credits": h.credits,
        }
        for h in heroes
    ]


@app.get("/heroes/{hero_id}")
def get_hero(hero_id: int, current_user: dict = Depends(get_current_user)):
    db = SessionLocal()
    hero = db.query(Hero).filter(Hero.id == hero_id).first()
    if not hero:
        db.close()
        raise HTTPException(status_code=404, detail="Hero not found")
    items = db.query(Equipment).filter(Equipment.hero_id == hero_id).all()
    db.close()
    return {
        "id": hero.id,
        "owner_id": hero.owner_id,
        "nickname": hero.nickname,
        "hero_class": hero.hero_class,
        "hp": hero.hp,
        "credits": hero.credits,
        "equipment": [
            {"id": i.id, "slot": i.slot, "item_name": i.item_name, "armor_bonus": i.armor_bonus}
            for i in items
        ],
    }


@app.patch("/heroes/{hero_id}")
def update_hero(hero_id: int, data: HeroUpdate, current_user: dict = Depends(get_current_user)):
    db = SessionLocal()
    hero = db.query(Hero).filter(Hero.id == hero_id).first()
    if not hero:
        db.close()
        raise HTTPException(status_code=404, detail="Hero not found")
    if hero.owner_id != current_user["user_id"]:
        db.close()
        raise HTTPException(status_code=403, detail="Not your hero")
    duplicate = db.query(Hero).filter(Hero.nickname == data.nickname, Hero.id != hero_id).first()
    if duplicate:
        db.close()
        raise HTTPException(status_code=400, detail="Nickname already taken")
    hero.nickname = data.nickname
    db.commit()
    db.refresh(hero)
    db.close()
    return {"id": hero.id, "nickname": hero.nickname}


@app.post("/heroes/{hero_id}/equip")
def equip_item(hero_id: int, item: EquipItem, current_user: dict = Depends(get_current_user)):
    db = SessionLocal()
    hero = db.query(Hero).filter(Hero.id == hero_id).first()
    if not hero:
        db.close()
        raise HTTPException(status_code=404, detail="Hero not found")
    if hero.owner_id != current_user["user_id"]:
        db.close()
        raise HTTPException(status_code=403, detail="Not your hero")
    occupied_slot = (
        db.query(Equipment)
        .filter(Equipment.hero_id == hero_id, Equipment.slot == item.slot)
        .first()
    )
    if occupied_slot:
        db.close()
        raise HTTPException(status_code=400, detail=f"Slot '{item.slot}' is already occupied")
    eq = Equipment(
        hero_id=hero_id, slot=item.slot, item_name=item.item_name, armor_bonus=item.armor_bonus
    )
    db.add(eq)
    db.commit()
    db.refresh(eq)
    db.close()
    return {
        "status": "equipped",
        "equipment_id": eq.id,
        "slot": eq.slot,
        "item_name": eq.item_name,
    }


@app.delete("/heroes/{hero_id}/equip/{equipment_id}")
def unequip_item(hero_id: int, equipment_id: int, current_user: dict = Depends(get_current_user)):
    db = SessionLocal()
    hero = db.query(Hero).filter(Hero.id == hero_id).first()
    if not hero:
        db.close()
        raise HTTPException(status_code=404, detail="Hero not found")
    if hero.owner_id != current_user["user_id"]:
        db.close()
        raise HTTPException(status_code=403, detail="Not your hero")
    eq = (
        db.query(Equipment)
        .filter(Equipment.id == equipment_id, Equipment.hero_id == hero_id)
        .first()
    )
    if not eq:
        db.close()
        raise HTTPException(status_code=404, detail="Equipment not found")
    db.delete(eq)
    db.commit()
    db.close()
    return {"status": "unequipped", "equipment_id": equipment_id}


@app.delete("/heroes/{hero_id}")
def delete_hero(hero_id: int, current_user: dict = Depends(get_current_user)):
    db = SessionLocal()
    hero = db.query(Hero).filter(Hero.id == hero_id).first()
    if not hero:
        db.close()
        raise HTTPException(status_code=404, detail="Hero not found")
    if hero.owner_id != current_user["user_id"]:
        db.close()
        raise HTTPException(status_code=403, detail="Not your hero")
    db.query(Equipment).filter(Equipment.hero_id == hero_id).delete()
    db.delete(hero)
    db.commit()
    r.delete(f"hero_session:{hero_id}")
    db.close()
    return {"status": "deleted", "hero_id": hero_id}
'''

with open("main.py", "w", encoding="utf-8") as f:
    f.write(main_py_code)

print("main.py generated:", len(main_py_code))