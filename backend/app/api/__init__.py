"""FastAPI 路由层。

每个模块暴露一个 ``router``（业务路由，路径自带 /api/v1 前缀）；
``meta`` 模块额外暴露 ``root_router`` 承载 /healthz、/readyz。
由 app.main 统一 include_router，本包不创建 FastAPI 应用实例。
"""
