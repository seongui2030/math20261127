FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    HOST=0.0.0.0 PORT=7860 TUTOR_AUTH=on DATA_SOURCE=supabase

# 허깅페이스 Space 는 일반 사용자(uid 1000)로 실행합니다
RUN useradd -m -u 1000 user
USER user
ENV PATH="/home/user/.local/bin:$PATH"
WORKDIR /home/user/app

COPY --chown=user requirements.txt .
RUN pip install --no-cache-dir --upgrade pip && pip install --no-cache-dir -r requirements.txt

COPY --chown=user app ./app
COPY --chown=user configs ./configs

EXPOSE 7860
CMD ["python", "-m", "app.server"]
