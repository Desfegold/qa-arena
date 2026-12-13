from typing import Optional
from fastapi import Query, Response
from sqlalchemy import DateTime, text

import os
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
    pvp_wins = Column(Integer, default=0)
    pve_kills = Column(Integer, default=0)
    deleted_at = Column(DateTime(timezone=True), nullable=True)


class Equipment(Base):
    __tablename__ = "equipment"
    id = Column(Integer, primary_key=True, index=True)
    hero_id = Column(Integer, ForeignKey("heroes.id", ondelete="CASCADE"))
    slot = Column(String)
    item_name = Column(String)
    armor_bonus = Column(Integer)


Base.metadata.create_all(bind=engine)
with engine.begin() as conn:
    conn.execute(text("ALTER TABLE heroes ADD COLUMN IF NOT EXISTS pvp_wins INTEGER DEFAULT 0"))
    conn.execute(text("ALTER TABLE heroes ADD COLUMN IF NOT EXISTS pve_kills INTEGER DEFAULT 0"))
    conn.execute(text("ALTER TABLE heroes ADD COLUMN IF NOT EXISTS deleted_at TIMESTAMPTZ NULL"))
    conn.execute(text("UPDATE heroes SET pvp_wins = 0 WHERE pvp_wins IS NULL"))
    conn.execute(text("UPDATE heroes SET pve_kills = 0 WHERE pve_kills IS NULL"))

SHOP_CATALOG = [
    {"id": 1, "slot": "weapon", "item_name": "Ржавый кинжал", "price": 100, "armor_bonus": 0},
    {"id": 2, "slot": "head", "item_name": "Кожаный капюшон", "price": 150, "armor_bonus": 3},
    {"id": 3, "slot": "legs", "item_name": "Поножи новобранца", "price": 200, "armor_bonus": 4},
    {"id": 4, "slot": "chest", "item_name": "Кольчуга стражи", "price": 350, "armor_bonus": 8},
    {"id": 5, "slot": "weapon", "item_name": "Клинок рассвета", "price": 500, "armor_bonus": 2},
    {"id": 6, "slot": "chest", "item_name": "Латный доспех титана", "price": 650, "armor_bonus": 15},
]


from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
bearer_scheme = HTTPBearer(auto_error=False)

app = FastAPI(title="QA Arena: Auth, Hero & Shop Service", version="1.7.0")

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


def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme)):
    authorization = f'Bearer {credentials.credentials}' if credentials else None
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
        r.delete(f"hero_purchases:{h.id}")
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
    r.setex(
        f"hero_session:{hero.id}",
        300,
        json.dumps({"nickname": hero.nickname, "status": "online"}, ensure_ascii=False),
    )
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
def list_heroes(
    hero_class: Optional[str] = Query(None, description="Фильтр по классу: warrior, rogue, mage"),
    min_hp: Optional[int] = Query(None, ge=0, le=100, description="Минимальный запас HP"),
    limit: int = Query(50, ge=1, le=100, description="Лимит записей (1..100)"),
    offset: int = Query(0, ge=0, description="Смещение пагинации"),
    current_user: dict = Depends(get_current_user),
):
    db = SessionLocal()
    query = db.query(Hero).filter(Hero.deleted_at.is_(None))
    if hero_class:
        query = query.filter(Hero.hero_class == hero_class.lower())
    if min_hp is not None:
        query = query.filter(Hero.hp >= min_hp)
    heroes = query.order_by(Hero.id.asc()).offset(offset).limit(limit).all()
    db.close()
    return [
        {
            "id": h.id,
            "owner_id": h.owner_id,
            "nickname": h.nickname,
            "hero_class": h.hero_class,
            "hp": h.hp,
            "credits": h.credits,
            "pvp_wins": h.pvp_wins or 0,
            "pve_kills": h.pve_kills or 0,
            "debuff_ttl": max(0, r.ttl(f"debuff:weakness:{h.id}")),
        }
        for h in heroes
    ]


@app.get("/heroes/{hero_id}")
def get_hero(hero_id: int, current_user: dict = Depends(get_current_user)):
    db = SessionLocal()
    hero = db.query(Hero).filter(Hero.id == hero_id, Hero.deleted_at.is_(None)).first()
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
        "debuff_ttl": max(0, r.ttl(f"debuff:weakness:{hero.id}")),
        "equipment": [
            {"id": i.id, "slot": i.slot, "item_name": i.item_name, "armor_bonus": i.armor_bonus}
            for i in items
        ],
    }


@app.patch("/heroes/{hero_id}")
def update_hero(hero_id: int, data: HeroUpdate, current_user: dict = Depends(get_current_user)):
    db = SessionLocal()
    hero = db.query(Hero).filter(Hero.id == hero_id, Hero.deleted_at.is_(None)).first()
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
    raise HTTPException(
        status_code=403,
        detail="Direct item creation is disabled in v1.4.1. Purchase items via /heroes/{hero_id}/shop/buy/{item_id}",
    )

def _legacy_equip_item(hero_id: int, item: EquipItem, current_user: dict = Depends(get_current_user)):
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
    hero = db.query(Hero).filter(Hero.id == hero_id, Hero.deleted_at.is_(None)).first()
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
    hero = db.query(Hero).filter(Hero.id == hero_id, Hero.deleted_at.is_(None)).first()
    if not hero:
        db.close()
        raise HTTPException(status_code=404, detail="Hero not found")
    if hero.owner_id != current_user["user_id"]:
        db.close()
        raise HTTPException(status_code=403, detail="Not your hero")
    hero.deleted_at = datetime.now(timezone.utc)
    db.commit()
    r.delete(f"hero_session:{hero_id}")
    r.delete(f"hero_purchases:{hero_id}")
    db.close()
    return {"status": "soft_deleted", "hero_id": hero_id}


@app.get("/shop/items")
def get_shop_items(current_user: dict = Depends(get_current_user)):
    return SHOP_CATALOG


@app.post("/heroes/{hero_id}/shop/buy/{item_id}")
def buy_shop_item(hero_id: int, item_id: int, current_user: dict = Depends(get_current_user)):
    db = SessionLocal()
    hero = (
        db.query(Hero)
        .filter(Hero.id == hero_id, Hero.deleted_at.is_(None))
        .with_for_update()
        .first()
    )
    if not hero:
        db.close()
        raise HTTPException(status_code=404, detail="Hero not found")
    if hero.owner_id != current_user["user_id"]:
        db.close()
        raise HTTPException(status_code=403, detail="Not your hero")

    catalog_item = next((i for i in SHOP_CATALOG if i["id"] == item_id), None)
    if not catalog_item:
        db.close()
        raise HTTPException(status_code=404, detail="Shop item not found")

    if hero.credits < catalog_item["price"]:
        db.close()
        raise HTTPException(status_code=400, detail="Not enough credits")

    occupied_slot = (
        db.query(Equipment)
        .filter(Equipment.hero_id == hero_id, Equipment.slot == catalog_item["slot"])
        .first()
    )
    if occupied_slot:
        db.close()
        raise HTTPException(
            status_code=400, detail=f"Slot '{catalog_item['slot']}' is already occupied"
        )

    hero.credits -= catalog_item["price"]
    eq = Equipment(
        hero_id=hero_id,
        slot=catalog_item["slot"],
        item_name=catalog_item["item_name"],
        armor_bonus=catalog_item["armor_bonus"],
    )
    db.add(eq)
    db.commit()
    db.refresh(hero)
    db.refresh(eq)

    purchase_log = json.dumps(
        {
            "item_id": catalog_item["id"],
            "item_name": catalog_item["item_name"],
            "price": catalog_item["price"],
            "remaining_credits": hero.credits,
        },
        ensure_ascii=False,
    )
    r.lpush(f"hero_purchases:{hero_id}", purchase_log)
    r.expire(f"hero_purchases:{hero_id}", 3600)

    db.close()
    return {
        "status": "purchased",
        "item_name": catalog_item["item_name"],
        "remaining_credits": hero.credits,
        "equipment_id": eq.id,
    }


@app.post("/heroes/{hero_id}/farm")
def farm_credits(hero_id: int, current_user: dict = Depends(get_current_user)):
    db = SessionLocal()
    hero = db.query(Hero).filter(Hero.id == hero_id, Hero.deleted_at.is_(None)).first()
    if not hero:
        db.close()
        raise HTTPException(status_code=404, detail="Hero not found")
    if hero.owner_id != current_user["user_id"]:
        db.close()
        raise HTTPException(status_code=403, detail="Not your hero")
    if hero.credits + 50 > 10000:
        db.close()
        raise HTTPException(status_code=400, detail="Credits cap reached (10000)")
    hero.credits += 50
    db.commit()
    db.refresh(hero)
    db.close()
    return {"status": "rewarded", "added": 50, "credits": hero.credits}


CLASS_BASE_DAMAGE = {
    "warrior": 25,
    "rogue": 30,
    "mage": 35,
}


class FightRequest(BaseModel):
    attacker_id: int
    defender_id: int


MOBS_CATALOG = [
    {"id": 1, "name": "Пещерный слизень", "hp": 30, "armor": 0, "attack": 8, "reward": 25, "cooldown": 15},
    {"id": 2, "name": "Орк-налётчик", "hp": 80, "armor": 5, "attack": 18, "reward": 60, "cooldown": 30},
    {"id": 3, "name": "Дракон Арены", "hp": 200, "armor": 15, "attack": 32, "reward": 200, "cooldown": 60},
]


class PveRequest(BaseModel):
    hero_id: int


def enforce_rate_limit(key: str, max_calls: int = 5, window_sec: int = 10):
    current = r.incr(key)
    if current == 1:
        r.expire(key, window_sec)
    if current > max_calls:
        ttl = max(1, r.ttl(key))
        raise HTTPException(
            status_code=429,
            detail=f"Rate limit exceeded ({max_calls} hits per {window_sec}s). Retry in {ttl}s",
            headers={"Retry-After": str(ttl)},
        )


@app.post("/arena/fight")
def arena_fight(data: FightRequest, current_user: dict = Depends(get_current_user)):
    if data.attacker_id == data.defender_id:
        raise HTTPException(status_code=400, detail="Hero cannot attack itself")

    db = SessionLocal()
    attacker = db.query(Hero).filter(Hero.id == data.attacker_id, Hero.deleted_at.is_(None)).first()
    defender = db.query(Hero).filter(Hero.id == data.defender_id, Hero.deleted_at.is_(None)).first()

    if not attacker:
        db.close()
        raise HTTPException(status_code=404, detail="Attacker hero not found")
    if not defender:
        db.close()
        raise HTTPException(status_code=404, detail="Defender hero not found")
    if attacker.owner_id != current_user["user_id"]:
        db.close()
        raise HTTPException(status_code=403, detail="Not your attacker hero")
    if attacker.owner_id == defender.owner_id:
        db.close()
        raise HTTPException(status_code=400, detail="Cannot attack your own hero")
    try:
        enforce_rate_limit(f"rate:fight:{attacker.id}", max_calls=5, window_sec=10)
    except HTTPException:
        db.close()
        raise

    if attacker.hp <= 0:
        db.close()
        raise HTTPException(status_code=400, detail="Attacker is knocked out (0 HP). Heal first")
    if defender.hp <= 0:
        db.close()
        raise HTTPException(status_code=400, detail="Defender is already knocked out (0 HP)")

    defender_items = db.query(Equipment).filter(Equipment.hero_id == defender.id).all()
    total_armor = sum(i.armor_bonus for i in defender_items)
    weakened = bool(r.exists(f"debuff:weakness:{attacker.id}"))
    base_dmg = CLASS_BASE_DAMAGE.get(attacker.hero_class, 25)
    if weakened:
        base_dmg = base_dmg // 2
    net_damage = max(3 if weakened else 5, base_dmg - total_armor)

    defender.hp = max(0, defender.hp - net_damage)
    knockout = defender.hp == 0
    reward = 100 if knockout else 15
    attacker.credits = min(10000, attacker.credits + reward)
    if knockout:
        attacker.pvp_wins = (attacker.pvp_wins or 0) + 1

    db.commit()
    db.refresh(attacker)
    db.refresh(defender)

    battle_record = {
        "mode": "pvp",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "attacker": {"id": attacker.id, "nickname": attacker.nickname, "class": attacker.hero_class},
        "defender": {"id": defender.id, "nickname": defender.nickname, "armor": total_armor},
        "damage_dealt": net_damage,
        "defender_hp_left": defender.hp,
        "knockout": knockout,
        "reward_credits": reward,
    }
    r.lpush("arena:battles", json.dumps(battle_record, ensure_ascii=False))
    r.ltrim("arena:battles", 0, 19)

    db.close()
    return {
        "status": "knockout" if knockout else "hit",
        "damage_dealt": net_damage,
        "defender_armor": total_armor,
        "defender_hp_left": defender.hp,
        "reward_credits": reward,
        "attacker_credits": attacker.credits,
        "attacker_pvp_wins": attacker.pvp_wins,
        "attacker_weakened": weakened,
    }


@app.get("/arena/mobs")
def get_arena_mobs(current_user: dict = Depends(get_current_user)):
    return MOBS_CATALOG


@app.post("/arena/pve/{mob_id}")
def fight_pve_mob(mob_id: int, data: PveRequest, current_user: dict = Depends(get_current_user)):
    mob = next((m for m in MOBS_CATALOG if m["id"] == mob_id), None)
    if not mob:
        raise HTTPException(status_code=404, detail="Mob not found")

    db = SessionLocal()
    hero = db.query(Hero).filter(Hero.id == data.hero_id, Hero.deleted_at.is_(None)).first()
    if not hero:
        db.close()
        raise HTTPException(status_code=404, detail="Hero not found")
    if hero.owner_id != current_user["user_id"]:
        db.close()
        raise HTTPException(status_code=403, detail="Not your hero")
    if hero.hp <= 0:
        db.close()
        raise HTTPException(status_code=400, detail="Hero is knocked out (0 HP). Heal first")

    cooldown_key = f"mob_cooldown:{hero.id}:{mob_id}"
    ttl = r.ttl(cooldown_key)
    if ttl and ttl > 0:
        db.close()
        raise HTTPException(
            status_code=429,
            detail=f"Mob '{mob['name']}' is respawning. Wait {ttl}s",
            headers={"Retry-After": str(ttl)},
        )

    hero_items = db.query(Equipment).filter(Equipment.hero_id == hero.id).all()
    hero_armor = sum(i.armor_bonus for i in hero_items)
    weakened = bool(r.exists(f"debuff:weakness:{hero.id}"))
    base_hero_atk = CLASS_BASE_DAMAGE.get(hero.hero_class, 25)
    if weakened:
        base_hero_atk = base_hero_atk // 2
    hero_dmg = max(3 if weakened else 5, base_hero_atk - mob["armor"])
    mob_dmg = max(2, mob["attack"] - hero_armor)

    mob_hp = mob["hp"]
    rounds = 0
    while mob_hp > 0 and hero.hp > 0 and rounds < 15:
        rounds += 1
        mob_hp = max(0, mob_hp - hero_dmg)
        if mob_hp == 0:
            break
        hero.hp = max(0, hero.hp - mob_dmg)

    victory = mob_hp == 0
    reward = mob["reward"] if victory else 0
    if victory:
        hero.pve_kills = (hero.pve_kills or 0) + 1
        hero.credits = min(10000, hero.credits + reward)
        r.setex(cooldown_key, mob["cooldown"], "1")

    db.commit()
    db.refresh(hero)

    battle_record = {
        "mode": "pve",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "hero": {"id": hero.id, "nickname": hero.nickname, "armor": hero_armor},
        "mob": {"id": mob["id"], "name": mob["name"]},
        "rounds": rounds,
        "victory": victory,
        "hero_hp_left": hero.hp,
        "reward_credits": reward,
        "cooldown_sec": mob["cooldown"] if victory else 0,
    }
    r.lpush("arena:battles", json.dumps(battle_record, ensure_ascii=False))
    r.ltrim("arena:battles", 0, 19)

    db.close()
    return {
        "status": "victory" if victory else "defeat",
        "mob_name": mob["name"],
        "rounds": rounds,
        "hero_hp_left": hero.hp,
        "mob_hp_left": mob_hp,
        "reward_credits": reward,
        "hero_credits": hero.credits,
        "pve_kills": hero.pve_kills,
        "cooldown_sec": mob["cooldown"] if victory else 0,
        "hero_weakened": weakened,
    }


@app.get("/arena/leaderboard")
def get_arena_leaderboard(current_user: dict = Depends(get_current_user)):
    db = SessionLocal()
    rows = db.execute(
        text(
            """
            SELECT
                h.id AS hero_id,
                h.nickname,
                h.hero_class,
                u.username AS owner,
                COALESCE(h.pvp_wins, 0) AS pvp_wins,
                COALESCE(h.pve_kills, 0) AS pve_kills,
                (COALESCE(h.pvp_wins, 0) * 3 + COALESCE(h.pve_kills, 0)) AS rating_score,
                COALESCE(SUM(e.armor_bonus), 0) AS total_armor,
                h.credits,
                (h.deleted_at IS NOT NULL) AS is_archived
            FROM heroes h
            JOIN users u ON h.owner_id = u.id
            LEFT JOIN equipment e ON h.id = e.hero_id
            GROUP BY h.id, h.nickname, h.hero_class, u.username, h.pvp_wins, h.pve_kills, h.credits, h.deleted_at
            ORDER BY rating_score DESC, pvp_wins DESC, pve_kills DESC, h.id ASC
            LIMIT 20
            """
        )
    ).mappings().all()
    db.close()
    return [dict(row) for row in rows]


@app.get("/arena/logs")
def get_arena_logs(current_user: dict = Depends(get_current_user)):
    raw_logs = r.lrange("arena:battles", 0, 19)
    return [json.loads(entry) for entry in raw_logs]


@app.post("/heroes/{hero_id}/heal")
def heal_hero(hero_id: int, current_user: dict = Depends(get_current_user)):
    db = SessionLocal()
    hero = db.query(Hero).filter(Hero.id == hero_id, Hero.deleted_at.is_(None)).first()
    if not hero:
        db.close()
        raise HTTPException(status_code=404, detail="Hero not found")
    if hero.owner_id != current_user["user_id"]:
        db.close()
        raise HTTPException(status_code=403, detail="Not your hero")
    if hero.hp <= 0:
        db.close()
        raise HTTPException(status_code=400, detail="Hero is knocked out (0 HP). Use /heroes/{id}/revive first")
    if hero.hp >= 100:
        db.close()
        raise HTTPException(status_code=400, detail="Hero already at full HP (100)")
    if hero.credits < 30:
        db.close()
        raise HTTPException(status_code=400, detail="Not enough credits (heal costs 30)")

    hero.credits -= 30
    hero.hp = 100
    db.commit()
    db.refresh(hero)
    db.close()
    return {"status": "healed", "hp": hero.hp, "remaining_credits": hero.credits}


@app.post("/heroes/{hero_id}/revive")
def revive_hero(hero_id: int, current_user: dict = Depends(get_current_user)):
    db = SessionLocal()
    hero = db.query(Hero).filter(Hero.id == hero_id, Hero.deleted_at.is_(None)).first()
    if not hero:
        db.close()
        raise HTTPException(status_code=404, detail="Hero not found")
    if hero.owner_id != current_user["user_id"]:
        db.close()
        raise HTTPException(status_code=403, detail="Not your hero")
    if hero.hp > 0:
        db.close()
        raise HTTPException(status_code=400, detail=f"Hero is alive ({hero.hp} HP). Revive is only available at 0 HP")
    if hero.credits < 75:
        db.close()
        raise HTTPException(status_code=400, detail="Not enough credits (revive costs 75)")

    hero.credits -= 75
    hero.hp = 50
    r.setex(f"debuff:weakness:{hero.id}", 30, "weakness_50pct")
    db.commit()
    db.refresh(hero)
    db.close()
    return {
        "status": "revived",
        "hp": hero.hp,
        "remaining_credits": hero.credits,
        "debuff": "weakness_50pct",
        "debuff_ttl_sec": 30,
    }
