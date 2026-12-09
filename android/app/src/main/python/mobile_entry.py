import os, sys
from pathlib import Path
from zipfile import ZipFile
def serve(base, archive):
    root = Path(base) / "dashboard"
    root.mkdir(exist_ok=True)
    with ZipFile(archive) as z:
        z.extractall(root)
    os.chdir(root / "backend")
    sys.path.insert(0, str(root / "backend"))
    from app.main import app
    from fastapi.staticfiles import StaticFiles
    from fastapi.responses import FileResponse
    app.router.routes[:] = [r for r in app.router.routes if getattr(r, "path", None) != "/"]
    app.mount("/", StaticFiles(directory=str(root / "frontend" / "dist"), html=True), name="dashboard")
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=18765, loop="asyncio", http="h11", ws="none", log_config=None)
