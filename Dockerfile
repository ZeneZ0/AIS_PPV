FROM python:3.12-slim-bookworm
WORKDIR /srv/ppv
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libx11-6 libxext6 libxrender1 libgomp1 libnsl2 ca-certificates && apt-get clean
COPY requirements.txt .
RUN python -m pip install -r requirements.txt && sumo --version && netconvert --version
COPY . .
CMD ["python","-m","uvicorn","app.main:app","--host","0.0.0.0","--port","8000"]
