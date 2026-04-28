from __future__ import annotations
"""结构化数据源路由：CRUD + 连接测试 + 同步"""
import threading
from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from sqlalchemy.orm import Session
from app.database import get_db
from app.models.user import User, UserRole
from app.models.data_source import DataSource
from app.schemas.datasource import DataSourceCreate, DataSourceUpdate, DataSourceOut, SyncResult
from app.core.auth import get_current_active_user, require_roles
from app.core.security import encrypt_field
from app.services.datasource_service import test_connection, sync_datasource

router = APIRouter(prefix="/datasources", tags=["数据源管理"])

_REQUIRE_ADMIN = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.CATEGORY_ADMIN))


@router.get("/", response_model=list[DataSourceOut], summary="获取数据源列表")
def list_datasources(
    db: Session = Depends(get_db),
    _: User = Depends(get_current_active_user),
):
    return db.query(DataSource).order_by(DataSource.created_at.desc()).all()


@router.post("/", response_model=DataSourceOut, summary="新建数据源")
def create_datasource(
    payload: DataSourceCreate,
    db: Session = Depends(get_db),
    current_user: User = _REQUIRE_ADMIN,
):
    ds = DataSource(
        name=payload.name,
        db_type=payload.db_type,
        host=payload.host,
        port=payload.port,
        database_name=payload.database_name,
        username=payload.username,
        password=encrypt_field(payload.password or ""),
        query_or_table=payload.query_or_table,
        kb_id=payload.kb_id,
        created_by=current_user.id,
    )
    db.add(ds)
    db.commit()
    db.refresh(ds)
    return ds


@router.put("/{ds_id}", response_model=DataSourceOut, summary="更新数据源")
def update_datasource(
    ds_id: int,
    payload: DataSourceUpdate,
    db: Session = Depends(get_db),
    _: User = _REQUIRE_ADMIN,
):
    ds = db.get(DataSource, ds_id)
    if not ds:
        raise HTTPException(status_code=404, detail="数据源不存在")
    update_data = payload.model_dump(exclude_none=True)
    # 若本次更新包含密码，重新加密
    if "password" in update_data and update_data["password"]:
        update_data["password"] = encrypt_field(update_data["password"])
    for field, value in update_data.items():
        setattr(ds, field, value)
    db.commit()
    db.refresh(ds)
    return ds


@router.delete("/{ds_id}", status_code=204, summary="删除数据源")
def delete_datasource(
    ds_id: int,
    db: Session = Depends(get_db),
    _: User = _REQUIRE_ADMIN,
):
    ds = db.get(DataSource, ds_id)
    if not ds:
        raise HTTPException(status_code=404, detail="数据源不存在")
    db.delete(ds)
    db.commit()


@router.post("/{ds_id}/test", summary="测试连接")
def test_ds_connection(
    ds_id: int,
    db: Session = Depends(get_db),
    _: User = _REQUIRE_ADMIN,
):
    ds = db.get(DataSource, ds_id)
    if not ds:
        raise HTTPException(status_code=404, detail="数据源不存在")
    success, message = test_connection(ds)
    return {"success": success, "message": message}


@router.post("/{ds_id}/sync", response_model=SyncResult, summary="立即同步数据源")
def sync_ds(
    ds_id: int,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    _: User = _REQUIRE_ADMIN,
):
    ds = db.get(DataSource, ds_id)
    if not ds:
        raise HTTPException(status_code=404, detail="数据源不存在")
    if ds.sync_status == "syncing":
        raise HTTPException(status_code=409, detail="正在同步中，请稍后再试")

    # 在后台线程中同步，避免阻塞请求
    def _run():
        from app.database import SessionLocal
        _db = SessionLocal()
        try:
            sync_datasource(ds_id, _db)
        finally:
            _db.close()

    t = threading.Thread(target=_run, daemon=True)
    t.start()

    # 标记为同步中并立即返回
    ds.sync_status = "syncing"
    db.commit()
    return SyncResult(success=True, rows_synced=0, message="同步已在后台启动，请稍后刷新查看结果")
