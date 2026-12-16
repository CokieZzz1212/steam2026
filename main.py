from fastapi import FastAPI, Query, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, Response
from parser import parse_replay, ReplayError, RetryableError
from image_gen import generate_share_image

app = FastAPI(title="Steam Replay 年度回顾工具")

app.mount("/static", StaticFiles(directory="."), name="static")

@app.get("/")
async def root():
    return FileResponse("index.html")


@app.get("/api/replay")
async def api_replay(url: str = Query(..., description="Steam年度回顾分享链接")):
    try:
        data = parse_replay(url)
        return data
    except ReplayError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except RetryableError as e:
        raise HTTPException(status_code=503, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"服务器内部错误: {str(e)}")


@app.get("/api/generate_image")
async def api_gen_image(url: str = Query(...)):
    """生成长分享图片，直接返回png二进制"""
    try:
        data = parse_replay(url)
        img_bytes = generate_share_image(data)
        return Response(content=img_bytes, media_type="image/png")
    except ReplayError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000)
