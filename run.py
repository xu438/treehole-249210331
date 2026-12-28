import os

from waitress import serve

from app import app


def main():
    host = os.environ.get("HOST", "0.0.0.0")
    port = int(os.environ.get("PORT", "3000"))
    print(f"TreeHole is running at http://127.0.0.1:{port}/{app.config['STUDENT_ID']}/")
    # Waitress 默认会丢弃未列入可信代理的 X-Forwarded-For；ngrok 从本机
    # 回连，但会在该请求头中带上访客公网 IP，因此保留它交给 Flask 定位省份。
    serve(app, host=host, port=port, threads=8, clear_untrusted_proxy_headers=False)


if __name__ == "__main__":
    main()
