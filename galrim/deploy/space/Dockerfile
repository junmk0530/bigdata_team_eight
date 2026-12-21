FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONIOENCODING=utf-8 \
    GALRIM_PUBLIC=1 \
    GALRIM_HOST=0.0.0.0 \
    PORT=7860

RUN useradd -m -u 1000 user \
    && mkdir -p /app/data \
    && chown -R user /app
WORKDIR /app

COPY --chown=user requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY --chown=user galrim ./galrim
COPY --chown=user prompts ./prompts
COPY --chown=user entrypoint.sh .

USER user
EXPOSE 7860
CMD ["bash", "entrypoint.sh"]
