"""Flask 页面与批阅 API。

路由：
* ``GET /``            教师批阅页面；
* ``GET /healthz``     容器健康检查；
* ``POST /api/grade``   提交完整录入 JSON，返回批阅报告或 422 字段错误。
"""

from __future__ import annotations

import os
import logging

from flask import Flask, jsonify, render_template, request

from .engine import ValidationError, grade_payload

logger = logging.getLogger("grader")


def create_app() -> Flask:
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 * 1024  # 2 MB 足够

    @app.get("/")
    def index():
        return render_template("index.html")

    @app.get("/healthz")
    def healthz():
        return jsonify({"ok": True, "service": "inequality-grader"})

    @app.post("/api/grade")
    def api_grade():
        payload = request.get_json(silent=True)
        if payload is None:
            return jsonify({
                "ok": False,
                "errors": [{
                    "loc": "payload",
                    "message": "请求体不是合法的 JSON，请通过页面提交",
                    "position": None,
                    "text": None,
                }],
            }), 400
        try:
            report = grade_payload(payload)
        except ValidationError as exc:
            return jsonify({"ok": False, "errors": exc.errors}), 422
        except Exception as exc:  # noqa: BLE001 - 兜底，避免向页面抛栈
            logger.exception("grading failed")
            return jsonify({
                "ok": False,
                "errors": [{
                    "loc": "server",
                    "message": f"批阅引擎内部错误：{type(exc).__name__}: {exc}",
                    "position": None,
                    "text": None,
                }],
            }), 500
        return jsonify(report)

    return app


app = create_app()


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8000"))
    app.run(host="0.0.0.0", port=port, debug=False, threaded=True)
