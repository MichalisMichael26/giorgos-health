FROM python:3.12.7-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DEBUG=False
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN python deploy/hetzner/disable_push.py && python tools/render_template_patches.py && SECRET_KEY=build-only-not-for-runtime python manage.py collectstatic --no-input && python -m compileall -q core giorgos_health
EXPOSE 8000
CMD ["gunicorn", "giorgos_health.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "2", "--timeout", "60"]
