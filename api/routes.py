"""
HTTP 接口：/bli/list /bli/delete /bli/move /bli/mkdir /bli/rename
          /bli/trash/list /bli/trash/restore /bli/trash/purge
          /bli/output/list（只读，列出生成的图片/视频）
"""

import os

from aiohttp import web

from ..nodes import fileops
from ..nodes.utils import (
    iter_input_files, input_mtimes, SUPPORTED_IMAGE_FORMATS, SUPPORTED_VIDEO_FORMATS,
)

_FORMATS = {"image": SUPPORTED_IMAGE_FORMATS, "video": SUPPORTED_VIDEO_FORMATS}


def register_routes(routes):
    async def _json(request):
        try:
            data = await request.json()
        except Exception:
            raise fileops.FileOpError("invalid JSON body")
        if not isinstance(data, dict):
            raise fileops.FileOpError("invalid JSON body")
        return data

    def _str_list(value):
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            raise fileops.FileOpError("expected a list of strings")
        return value

    def _area(value):
        value = "input" if value is None else value
        if value not in ("input", "output"):
            raise fileops.FileOpError("invalid area")
        return value

    def _guard(handler):
        async def wrapper(request):
            try:
                return web.json_response(await handler(request))
            except fileops.FileOpError as e:
                return web.json_response({"error": str(e)}, status=400)
            except OSError as e:
                return web.json_response({"error": str(e)}, status=500)
        return wrapper

    @routes.get("/bli/list")
    @_guard
    async def bli_list(request):
        formats = _FORMATS.get(request.query.get("type", "image"))
        if formats is None:
            raise fileops.FileOpError("invalid type")
        files = sorted(
            f for f in iter_input_files()
            if os.path.splitext(f)[1].lower() in formats
        )
        mtimes = input_mtimes()
        return {
            "files": files,
            "folders": fileops.list_folders(),
            "mtimes": {f: mtimes.get(f, 0) for f in files},
        }

    @routes.post("/bli/delete")
    @_guard
    async def bli_delete(request):
        data = await _json(request)
        return fileops.delete_items(_str_list(data.get("paths")), _area(data.get("area")))

    @routes.post("/bli/move")
    @_guard
    async def bli_move(request):
        data = await _json(request)
        folder = data.get("folder", "")
        if not isinstance(folder, str):
            raise fileops.FileOpError("invalid folder")
        return fileops.move_files(_str_list(data.get("files")), folder)

    @routes.post("/bli/mkdir")
    @_guard
    async def bli_mkdir(request):
        data = await _json(request)
        return {"folder": fileops.make_folder(data.get("name"))}

    @routes.post("/bli/rename")
    @_guard
    async def bli_rename(request):
        data = await _json(request)
        return {"path": fileops.rename_item(data.get("path"), data.get("name"))}

    @routes.get("/bli/trash/list")
    @_guard
    async def bli_trash_list(request):
        # 回收站是整个 input 目录共用的，不按节点类型过滤
        return fileops.trash_list(fileops.ALL_MEDIA_FORMATS, request.query.get("folder"),
                                  _area(request.query.get("area")))

    @routes.post("/bli/trash/restore")
    @_guard
    async def bli_trash_restore(request):
        data = await _json(request)
        area = _area(data.get("area"))
        if data.get("folder") is not None:
            return fileops.trash_restore_in(data["folder"], _str_list(data.get("files")), area)
        return fileops.trash_restore(_str_list(data.get("names")), area)

    @routes.post("/bli/trash/purge")
    @_guard
    async def bli_trash_purge(request):
        data = await _json(request)
        area = _area(data.get("area"))
        if data.get("all") is True:
            return fileops.trash_purge(None, area)
        if data.get("folder") is not None:
            return fileops.trash_purge_in(data["folder"], _str_list(data.get("files")), area)
        return fileops.trash_purge(_str_list(data.get("names")), area)

    @routes.get("/bli/output/list")
    @_guard
    async def bli_output_list(request):
        formats = _FORMATS.get(request.query.get("type", "image"))
        if formats is None:
            raise fileops.FileOpError("invalid type")
        try:
            offset = int(request.query.get("offset", "0"))
            limit = int(request.query.get("limit", "100"))
        except ValueError:
            raise fileops.FileOpError("invalid offset/limit")
        if offset < 0 or not 1 <= limit <= 500:
            raise fileops.FileOpError("invalid offset/limit")
        return fileops.list_output(formats, request.query.get("q", ""), offset, limit)
