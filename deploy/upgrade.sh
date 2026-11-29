#!/usr/bin/env bash
# 周报系统生产环境一键备份与升级脚本
# 用法:
#   ./deploy/upgrade.sh                     # 自动备份 DB+配置密钥，拉取当前分支最新代码并构建迁移重启
#   ./deploy/upgrade.sh --with-minio        # 同时打包备份 data/minio 附件文件
#   ./deploy/upgrade.sh --branch dev        # 指定拉取分支
#   ./deploy/upgrade.sh --skip-pull         # 不执行 git pull，仅备份并重建/迁移/重启
#   ./deploy/upgrade.sh --force             # 即使代码已是最新也强制备份并重建重启
#   ./deploy/upgrade.sh --keep 15           # 保留最近 15 份备份（默认 10）

set -euo pipefail

cd "$(dirname "$0")/.."
PROJECT_DIR="$(pwd)"
COMPOSE_FILES=(-f deploy/compose.yaml -f deploy/compose.production.yaml)

REMOTE="origin"
BRANCH=""
BACKUP_ROOT="$PROJECT_DIR/backups"
KEEP_BACKUPS=10
WITH_MINIO=0
SKIP_PULL=0
FORCE_UPGRADE=0
NO_BUILD=0

usage() {
  cat <<'EOF'
周报系统生产环境一键备份与升级脚本

用法: ./deploy/upgrade.sh [选项]

选项:
  --branch <name>       指定要拉取的 Git 分支（默认使用当前分支）
  --remote <name>       指定 Git 远程名（默认 origin）
  --backup-dir <dir>    指定备份存放目录（默认 ./backups）
  --keep <N>            自动保留最近 N 份备份（默认 10，设 0 表示不自动清理）
  --with-minio          同时打包备份 data/minio 附件目录（文件较大时耗时较长）
  --skip-pull           跳过 git fetch/pull，仅执行备份、构建、迁移与重启
  --no-build            跳过 Docker 镜像构建（仅在确认只改了后端 Python 代码时使用）
  --force               即使远程无新提交，也继续执行备份与重建重启
  -h, --help            显示此帮助信息
EOF
}

while [ "$#" -gt 0 ]; do
  case "$1" in
    --branch)      BRANCH="${2:?--branch 需要指定分支名}"; shift 2 ;;
    --remote)      REMOTE="${2:?--remote 需要指定远程名}"; shift 2 ;;
    --backup-dir)  BACKUP_ROOT="${2:?--backup-dir 需要指定路径}"; shift 2 ;;
    --keep)        KEEP_BACKUPS="${2:?--keep 需要指定整数}"; shift 2 ;;
    --with-minio)  WITH_MINIO=1; shift ;;
    --skip-pull)   SKIP_PULL=1; shift ;;
    --no-build)    NO_BUILD=1; shift ;;
    --force)       FORCE_UPGRADE=1; shift ;;
    -h|--help)     usage; exit 0 ;;
    *)             echo "错误：未知参数 $1（使用 --help 查看用法）" >&2; exit 1 ;;
  esac
done

compose() {
  docker compose "${COMPOSE_FILES[@]}" "$@"
}

step() {
  echo ""
  echo "========================================"
  echo "  $1"
  echo "========================================"
}

# ── 0. 前置环境与仓库检查 ──
step "[0/5] 环境与仓库检查"

for cmd in docker git tar gzip; do
  if ! command -v "$cmd" >/dev/null 2>&1; then
    echo "错误：缺少必要命令 $cmd" >&2
    exit 1
  fi
done

if ! docker info >/dev/null 2>&1; then
  echo "错误：Docker 未运行或当前用户无权访问 Docker" >&2
  exit 1
fi

if [ ! -f deploy/config/app.env ]; then
  echo "错误：未找到 deploy/config/app.env，请先确认已在生产目录执行过 ./deploy/setup.sh" >&2
  exit 1
fi

OLD_COMMIT="$(git rev-parse --short HEAD)"
OLD_COMMIT_FULL="$(git rev-parse HEAD)"
CURRENT_BRANCH="$(git rev-parse --abbrev-ref HEAD)"
if [ -z "$BRANCH" ]; then
  BRANCH="$CURRENT_BRANCH"
fi

echo "  项目目录: $PROJECT_DIR"
echo "  当前分支: $CURRENT_BRANCH ($OLD_COMMIT)"
echo "  目标分支: $REMOTE/$BRANCH"

if [ "$SKIP_PULL" -eq 0 ]; then
  DIRTY_FILES="$(git status --porcelain --untracked-files=no)"
  if [ -n "$DIRTY_FILES" ]; then
    echo "错误：检测到本地有未提交的跟踪文件修改，为避免覆盖服务器本地改动已中止升级：" >&2
    echo "$DIRTY_FILES" >&2
    echo "请先运行 git diff 查看，必要时执行 git stash 后再运行本脚本，或使用 --skip-pull。" >&2
    exit 1
  fi

  echo "  检查远程更新..."
  git fetch "$REMOTE" "$BRANCH"
  REMOTE_COMMIT="$(git rev-parse --short "$REMOTE/$BRANCH")"
  REMOTE_COMMIT_FULL="$(git rev-parse "$REMOTE/$BRANCH")"
  if [ "$OLD_COMMIT_FULL" = "$REMOTE_COMMIT_FULL" ] && [ "$FORCE_UPGRADE" -eq 0 ]; then
    echo "  ✓ 当前已是最新版本 ($OLD_COMMIT)，无需升级。（如需强制备份并重建，请加 --force）"
    exit 0
  fi

  echo "  即将合入的提交:"
  git log --oneline "${OLD_COMMIT_FULL}..${REMOTE_COMMIT_FULL}" || true
fi

# ── 1. 自动备份 ──
step "[1/5] 自动备份数据库与配置密钥"

TIMESTAMP="$(date +%Y%m%d_%H%M%S)"
BACKUP_DIR="$BACKUP_ROOT/${TIMESTAMP}_${OLD_COMMIT}"
mkdir -p "$BACKUP_DIR"
chmod 700 "$BACKUP_DIR"

# 记录当前版本元信息
{
  echo "backup_time=$TIMESTAMP"
  echo "branch=$CURRENT_BRANCH"
  echo "commit=$OLD_COMMIT_FULL"
  echo "commit_summary=$(git log -1 --pretty='%h %ad %s' --date=iso)"
} > "$BACKUP_DIR/meta.txt"

# 1.1 确保 PostgreSQL 在线并执行热备
echo "  检查 PostgreSQL 服务..."
compose up -d postgres >/dev/null
for i in $(seq 1 15); do
  if compose exec -T postgres pg_isready -U weekly_app -d weekly_report >/dev/null 2>&1; then
    break
  fi
  sleep 2
done

echo "  导出 PostgreSQL 数据库..."
DB_DUMP="$BACKUP_DIR/postgres.sql.gz"
compose exec -T postgres pg_dump -U weekly_app -d weekly_report --clean --if-exists \
  | gzip -c > "$DB_DUMP"
chmod 600 "$DB_DUMP"

if [ ! -s "$DB_DUMP" ]; then
  echo "错误：数据库备份文件为空，已中止升级！" >&2
  exit 1
fi
echo "  ✓ 数据库备份完成: $DB_DUMP ($(du -h "$DB_DUMP" | cut -f1))"

# 1.2 备份环境配置与密钥（保护加密主钥与各服务凭据）
echo "  备份 deploy/config 与 deploy/secrets..."
CONFIG_TAR="$BACKUP_DIR/config-secrets.tar.gz"
(
  umask 077
  tar -czf "$CONFIG_TAR" deploy/config deploy/secrets
)
chmod 600 "$CONFIG_TAR"
echo "  ✓ 配置与密钥备份完成: $CONFIG_TAR ($(du -h "$CONFIG_TAR" | cut -f1))"

# 1.3 可选：备份 MinIO 附件与知识库图片目录
if [ "$WITH_MINIO" -eq 1 ]; then
  if [ -d data/minio ]; then
    echo "  打包备份 data/minio 附件数据..."
    MINIO_TAR="$BACKUP_DIR/minio-data.tar.gz"
    tar -czf "$MINIO_TAR" data/minio
    chmod 600 "$MINIO_TAR"
    echo "  ✓ MinIO 数据备份完成: $MINIO_TAR ($(du -h "$MINIO_TAR" | cut -f1))"
  else
    echo "  跳过 data/minio（目录不存在或使用外部 S3）"
  fi
fi

# 1.4 写入一键回滚参考命令
cat > "$BACKUP_DIR/RESTORE_NOTES.txt" <<EOF
回滚步骤（如升级后出现异常，可在 $PROJECT_DIR 下按顺序执行）：

1. 回退代码到升级前版本:
   git checkout $OLD_COMMIT_FULL

2. 恢复 PostgreSQL 数据库:
   gunzip -c "$DB_DUMP" | docker compose -f deploy/compose.yaml -f deploy/compose.production.yaml exec -T postgres psql -U weekly_app -d weekly_report

3. 如需恢复配置与密钥:
   tar -xzf "$CONFIG_TAR" -C "$PROJECT_DIR"

4. 重新构建并启动服务:
   docker compose -f deploy/compose.yaml -f deploy/compose.production.yaml build api worker nginx
   docker compose -f deploy/compose.yaml -f deploy/compose.production.yaml up -d api worker scheduler nginx
EOF

# 1.5 清理超量旧备份
if [ "$KEEP_BACKUPS" -gt 0 ]; then
  mapfile -t ALL_BACKUPS < <(find "$BACKUP_ROOT" -mindepth 1 -maxdepth 1 -type d | sort)
  TOTAL="${#ALL_BACKUPS[@]}"
  if [ "$TOTAL" -gt "$KEEP_BACKUPS" ]; then
    REMOVE_COUNT=$((TOTAL - KEEP_BACKUPS))
    for ((idx = 0; idx < REMOVE_COUNT; idx++)); do
      rm -rf "${ALL_BACKUPS[$idx]}"
    done
    echo "  已自动清理 $REMOVE_COUNT 份旧备份（当前保留最近 $KEEP_BACKUPS 份）"
  fi
fi

# ── 2. 拉取最新代码 ──
if [ "$SKIP_PULL" -eq 0 ]; then
  step "[2/5] 拉取最新代码 ($REMOTE/$BRANCH)"
  if [ "$CURRENT_BRANCH" != "$BRANCH" ]; then
    git checkout "$BRANCH"
  fi
  git pull --ff-only "$REMOTE" "$BRANCH"
  NEW_COMMIT="$(git rev-parse --short HEAD)"
  echo "  ✓ 代码已更新: $OLD_COMMIT -> $NEW_COMMIT"
else
  step "[2/5] 跳过代码拉取 (--skip-pull)"
  NEW_COMMIT="$OLD_COMMIT"
fi

# ── 3. 构建镜像 ──
if [ "$NO_BUILD" -eq 0 ]; then
  step "[3/5] 构建最新镜像 (api, worker, nginx)"
  compose build api worker nginx
  echo "  ✓ 镜像构建完成"
else
  step "[3/5] 跳过镜像构建 (--no-build)"
fi

# ── 4. 数据库迁移与静态资源 ──
step "[4/5] 执行数据库迁移与静态文件收集"
compose run --rm api python backend/manage.py migrate --noinput
compose run --rm api python backend/manage.py collectstatic --noinput 2>&1 | tail -3 || true
echo "  ✓ 数据库迁移完成"

# ── 5. 重启服务并健康检查 ──
step "[5/5] 重启应用服务并验证健康状态"
compose up -d api worker scheduler nginx

echo "  等待 API 就绪..."
READY=0
for i in $(seq 1 20); do
  if compose exec -T api curl -sf http://localhost:8000/health/ready >/dev/null 2>&1; then
    READY=1
    break
  fi
  sleep 2
done

echo ""
compose ps
echo ""
if [ "$READY" -eq 1 ]; then
  echo "========================================"
  echo "  ✓ 升级完成！"
  echo "  版本变更: $OLD_COMMIT -> $NEW_COMMIT"
  echo "  本次备份: $BACKUP_DIR"
  echo "  回滚指引: $BACKUP_DIR/RESTORE_NOTES.txt"
  echo "========================================"
else
  echo "警告：容器已启动，但 /health/ready 在 40 秒内未返回就绪。" >&2
  echo "请执行以下命令排查日志：" >&2
  echo "  docker compose -f deploy/compose.yaml -f deploy/compose.production.yaml logs --tail=80 api" >&2
  echo "如需回滚，请查看: $BACKUP_DIR/RESTORE_NOTES.txt" >&2
  exit 1
fi
