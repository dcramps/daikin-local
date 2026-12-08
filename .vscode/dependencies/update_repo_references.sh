#!/usr/bin/env bash
# Update repository references throughout the workspace.
# Handles both SSH (git@host:owner/repo.git) and HTTPS remotes.

set -euo pipefail

echo "🔍 Getting repository information..."

REPO_URL=$(git remote get-url origin)

# Strip scheme+host, then user@host:, then trailing .git / slash
SLUG=$(printf '%s' "$REPO_URL" \
    | sed -E 's#^[a-zA-Z0-9+.-]+://[^/]+/##' \
    | sed -E 's#^[^@/]+@[^:/]+:##' \
    | sed -E 's#\.git$##' \
    | sed -E 's#/+$##')

case "$SLUG" in
    */*) ;;
    *) echo "❌ Could not parse owner/repo from '$REPO_URL'" >&2; exit 1 ;;
esac

NEW_OWNER=${SLUG%%/*}
NEW_REPO_NAME=${SLUG##*/}

echo "📋 Repository Details:"
echo "  Owner: $NEW_OWNER"
echo "  Repository: $NEW_REPO_NAME"
echo "  Full Name: $NEW_OWNER/$NEW_REPO_NAME"
echo ""

OLD_OWNER="shortmanflee"
OLD_REPO_NAME="HA-Integration-Template"

# Never touch VCS data, deps, backups, or this script itself
EXCLUDES=(
    --exclude-dir=.git
    --exclude-dir=.venv
    --exclude-dir=__pycache__
    --exclude-dir=node_modules
    --exclude='*.bak'
    --exclude='*.bak.*'
    --exclude='update_repo_references.sh'
)

# Escape the chars that are special inside a sed s||| command
sed_escape() {
    printf '%s' "$1" | sed -e 's/[\\&|]/\\&/g'
}

preview_changes() {
    local search_term="$1"
    echo "🔍 Preview of changes for '$search_term':"
    grep -r -n -F "${EXCLUDES[@]}" -- "$search_term" . 2>/dev/null \
        | head -10 | sed 's/^/  📄 /'
    echo ""
}

replace_in_files() {
    local search_term="$1"
    local replace_term="$2"
    local search_esc replace_esc files_found file tmp

    search_esc=$(sed_escape "$search_term")
    replace_esc=$(sed_escape "$replace_term")

    echo "🔍 Searching for '$search_term'..."

    files_found=$(grep -r -l -F "${EXCLUDES[@]}" -- "$search_term" . 2>/dev/null || true)

    if [ -z "$files_found" ]; then
        echo "  ✅ No files found containing '$search_term'"
        return
    fi

    echo "  📝 Files containing '$search_term':"
    printf '%s\n' "$files_found" | sed 's/^/    /'

    local reply
    read -p "  ❓ Replace '$search_term' with '$replace_term' in these files? (y/N): " -r reply
    if [[ ! $reply =~ ^[Yy]$ ]]; then
        echo "  ⏭️  Skipped"
        echo ""
        return
    fi

    while IFS= read -r file; do
        [ -n "$file" ] || continue
        [ -f "$file" ] || continue
        tmp=$(mktemp)
        sed "s|$search_esc|$replace_esc|g" "$file" > "$tmp"
        cat "$tmp" > "$file"   # keeps original permissions/owner
        rm -f "$tmp"
        echo "    ✅ Updated: $file"
    done <<< "$files_found"
    echo ""
}

preview_changes "$OLD_OWNER"
preview_changes "$OLD_REPO_NAME"

if [ "$OLD_OWNER" != "$NEW_OWNER" ] || [ "$OLD_REPO_NAME" != "$NEW_REPO_NAME" ]; then
    echo "🚀 Starting replacement process..."
    echo ""
    [ "$OLD_OWNER" = "$NEW_OWNER" ]      || replace_in_files "$OLD_OWNER" "$NEW_OWNER"
    [ "$OLD_REPO_NAME" = "$NEW_REPO_NAME" ] || replace_in_files "$OLD_REPO_NAME" "$NEW_REPO_NAME"
    echo "✅ Repository reference update complete!"
else
    echo "ℹ️  No changes needed - repository references are already correct."
fi

