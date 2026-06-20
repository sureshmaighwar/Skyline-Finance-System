#!/usr/bin/env bash
# Live VPS QuickBooks migration helper (backup, reset, CLI import, verify).
# Run on Ubuntu VPS as root or deploy; Django commands run as stayline.
#
# Usage:
#   export QB_DATA_DIR=/home/stayline/qb-data
#   sudo bash scripts/live-qb-migration.sh backup
#   sudo bash scripts/live-qb-migration.sh reset --confirm
#   # After UI: COA + Suppliers master
#   sudo bash scripts/live-qb-migration.sh import --confirm
#   sudo bash scripts/live-qb-migration.sh verify
#
# Dry-run (default for destructive steps without --confirm):
#   sudo bash scripts/live-qb-migration.sh reset
#   sudo bash scripts/live-qb-migration.sh import
set -euo pipefail

APP_DIR="${APP_DIR:-/var/www/stayline/skyline-finance}"
QB_DATA_DIR="${QB_DATA_DIR:-/var/www/stayline/skyline-finance/DATA}"
DB_NAME="${DB_NAME:-skyline_booking}"
BACKUP_DIR="${BACKUP_DIR:-/home/stayline/backups}"
PYTHON="${APP_DIR}/.venv/bin/python"
MANAGE="${PYTHON} ${APP_DIR}/manage.py"
export LANG="${LANG:-C.UTF-8}"
export PYTHONIOENCODING="${PYTHONIOENCODING:-utf-8}"

log() { echo "[live-qb-migration] $*"; }
die() { echo "[live-qb-migration] ERROR: $*" >&2; exit 1; }

require_app() {
  [ -d "$APP_DIR" ] || die "App dir missing: $APP_DIR"
  [ -x "$PYTHON" ] || die "Python venv missing: $PYTHON"
}

require_qb_dir() {
  [ -d "$QB_DATA_DIR" ] || die "QB_DATA_DIR not found: $QB_DATA_DIR (upload CSV/XLS first)"
}

run_stayline() {
  sudo -u stayline env QB_DATA_DIR="$QB_DATA_DIR" "$@"
}

coa_csv() {
  local f
  for f in \
    "${QB_DATA_DIR}/SkyLine Tours_Account List.csv" \
    "${QB_DATA_DIR}/SkyLine Tours_Account list.csv"; do
    if [ -f "$f" ]; then
      echo "$f"
      return 0
    fi
  done
  return 1
}

unpaid_xls() {
  local f="${QB_DATA_DIR}/Unpaid Bills.xls"
  [ -f "$f" ] && echo "$f" || return 1
}

cmd_backup() {
  require_app
  mkdir -p "$BACKUP_DIR"
  local out="${BACKUP_DIR}/${DB_NAME}-$(date +%F-%H%M).sql"
  log "Backing up ${DB_NAME} -> ${out}"
  sudo -u postgres pg_dump "$DB_NAME" > "$out"
  log "Backup complete: ${out}"
}

cmd_reset() {
  require_app
  local confirm_flag=()
  if [ "${1:-}" = "--confirm" ]; then
    confirm_flag=(--confirm)
    log "RESET: will delete QB migration data (suppliers, register, bills, expenses, ...)"
  else
    log "Dry-run reset counts (pass --confirm to execute):"
  fi
  run_stayline "$MANAGE" reset_quickbooks_migration \
    "${confirm_flag[@]}" \
    --all \
    --include-suppliers \
    --reset-coa-balances
}

cmd_import() {
  require_app
  require_qb_dir
  local confirm_flag=()
  if [ "${1:-}" = "--confirm" ]; then
    confirm_flag=(--confirm)
  else
    log "Dry-run / preview mode where supported (pass --confirm to write)"
  fi

  log "Step 3/7: import_projects_xlsx"
  run_stayline "$MANAGE" import_projects_xlsx --dir "$QB_DATA_DIR"

  log "Step 4/7: GL pipeline (13 files, skip COA/suppliers - import via UI first)"
  run_stayline "$MANAGE" reset_and_reimport_gl \
    "${confirm_flag[@]}" \
    --skip-reset \
    --skip-coa \
    --skip-suppliers-import \
    --skip-projects \
    --csv-dir "$QB_DATA_DIR"

  if [ "${#confirm_flag[@]}" -eq 0 ]; then
    log "Skipping backfill/repair/links/reconcile/validate without --confirm"
    return 0
  fi

  log "Step 5/7: backfill_gl_documents"
  run_stayline "$MANAGE" backfill_gl_documents --csv-dir "$QB_DATA_DIR" --confirm

  log "Step 5b: repair_bill_due_dates"
  run_stayline "$MANAGE" repair_bill_due_dates --confirm

  log "Step 6/7: backfill_project_links (all projects)"
  run_stayline "$MANAGE" backfill_project_links --csv-dir "$QB_DATA_DIR" --confirm

  log "Step 7/7: reconcile_coa_bank_balances"
  local coa
  if coa=$(coa_csv); then
    run_stayline "$MANAGE" reconcile_coa_bank_balances --confirm --coa-csv "$coa"
  else
    log "Account List CSV not found - skipping reconcile (add SkyLine Tours_Account List.csv)"
    run_stayline "$MANAGE" reconcile_coa_bank_balances --confirm
  fi

  log "Validation: validate_gl_supplier_ap"
  local validate_args=(--compare-db --vendor-only --match-supplier-master --egp-banner --csv-dir "$QB_DATA_DIR")
  if unpaid=$(unpaid_xls); then
    validate_args+=(--unpaid-xls "$unpaid")
  fi
  run_stayline "$MANAGE" validate_gl_supplier_ap "${validate_args[@]}"
}

cmd_repair() {
  require_app
  require_qb_dir
  if [ "${1:-}" != "--confirm" ]; then
    log "Dry-run repair (pass --confirm to execute restore + dedupe)"
    return 0
  fi
  local unpaid
  unpaid=$(unpaid_xls) || die "Unpaid Bills.xls not found in $QB_DATA_DIR"
  log "Repair banner from Unpaid Bills.xls"
  run_stayline "$MANAGE" restore_open_bills_from_unpaid_xls --xls "$unpaid" --confirm
  run_stayline "$MANAGE" dedupe_open_bills --confirm --egp-only
  log "Repair complete — run verify"
}

cmd_assess() {
  require_app
  run_stayline "$MANAGE" qb_migration assess --csv-dir "$QB_DATA_DIR"
}

cmd_verify() {
  require_app
  log "Supplier AP validation"
  local validate_args=(--compare-db --egp-banner --csv-dir "$QB_DATA_DIR")
  if [ -d "$QB_DATA_DIR" ] && unpaid=$(unpaid_xls); then
    validate_args+=(--unpaid-xls "$unpaid")
  fi
  run_stayline "$MANAGE" validate_gl_supplier_ap "${validate_args[@]}" || true

  log "Unit 108 project transaction count"
  run_stayline "$MANAGE" shell -c "
from core.models import CustomerProject
from core.project_services import list_project_transactions
p = CustomerProject.objects.filter(name__icontains='Unit 108').first()
print('project_id', p.id if p else None, 'name', p.name if p else None)
if p:
    r = list_project_transactions(p.id, limit=2000)
    print('transaction_count', r['count'])
    from collections import Counter
    print('sources', dict(Counter(x['source'] for x in r['results'])))
"

  log "Verify complete - check Suppliers banner in SPA and hard refresh (Ctrl+Shift+R)"
}

usage() {
  cat <<EOF
Live QuickBooks migration helper

  QB_DATA_DIR=${QB_DATA_DIR}
  APP_DIR=${APP_DIR}

Commands:
  backup              pg_dump ${DB_NAME}
  reset [--confirm]   reset_quickbooks_migration --all --include-suppliers --reset-coa-balances
  import [--confirm]  projects + GL pipeline + backfill + project links + reconcile + validate
                      (run COA + Suppliers master via UI before import --confirm)
  verify              validate_gl_supplier_ap + Unit 108 count
  repair [--confirm]  restore_open_bills_from_unpaid_xls + dedupe_open_bills (banner repair)
  assess              qb_migration assess (DB counts vs data dir)

Example full flow:
  export QB_DATA_DIR=/home/stayline/qb-data
  sudo bash scripts/live-qb-migration.sh backup
  sudo bash scripts/live-qb-migration.sh reset --confirm
  # UI: Account List + Suppliers master
  sudo bash scripts/live-qb-migration.sh import --confirm
  sudo bash scripts/live-qb-migration.sh verify
EOF
}

main() {
  local cmd="${1:-}"
  shift || true
  case "$cmd" in
    backup) cmd_backup "$@" ;;
    reset) cmd_reset "$@" ;;
    import) cmd_import "$@" ;;
    verify) cmd_verify "$@" ;;
    repair) cmd_repair "$@" ;;
    assess) cmd_assess "$@" ;;
    help|--help|-h|"") usage ;;
    *) die "Unknown command: $cmd (try: backup | reset | import | verify | repair | assess)" ;;
  esac
}

main "$@"
