# Upgrades and backups

## Upgrading

Back up first: there's no way to downgrade a database once migrated.

```sh
git pull
docker compose up -d --build --wait
```

Database migrations run by themselves at startup. Older SDKs keep working with newer servers.

## Backing up

Both databases are needed, and belong together, with the checkpoints volume if you keep them
there. Stop the server first, so they match; SDKs just wait, and catch up afterwards.

```sh
mkdir -p backup
docker compose stop losscape

docker compose exec -T postgres pg_dump -U losscape -Fc losscape > backup/postgres.dump

docker compose stop clickhouse
docker run --rm -v losscape_clickhouse:/data:ro -v "$PWD/backup":/backup alpine \
    tar czf /backup/clickhouse.tar.gz -C /data .
docker run --rm -v losscape_checkpoints:/data:ro -v "$PWD/backup":/backup alpine \
    tar cf /backup/checkpoints.tar -C /data .

docker compose up -d --wait
```

Keep your `.env` as well. To restore, into an empty deployment with the same passwords:

```sh
docker compose down -v
docker compose up -d --wait postgres
docker compose exec -T postgres pg_restore -U losscape -d losscape < backup/postgres.dump

docker run --rm -v losscape_clickhouse:/data -v "$PWD/backup":/backup alpine \
    sh -c 'rm -rf /data/* && tar xzf /backup/clickhouse.tar.gz -C /data && chown -R 101:101 /data'
docker run --rm -v losscape_checkpoints:/data -v "$PWD/backup":/backup alpine \
    sh -c 'rm -rf /data/* && tar xf /backup/checkpoints.tar -C /data && chown -R 65532:65532 /data'

docker compose up -d --wait
```

Try a restore once, somewhere safe, before you depend on it.
