# Schema migrations with Alembic. The image carries alembic.ini and the migration scripts;
# arguments go straight to the alembic CLI, e.g. `upgrade head`, `current`, `history`, `stamp 0001`.
FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
ENTRYPOINT ["alembic"]
CMD ["current"]
