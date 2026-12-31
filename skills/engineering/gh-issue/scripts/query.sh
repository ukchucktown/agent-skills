#!/bin/sh
set -eu

usage() {
  echo "usage: query.sh status|start|finish|project-status|clean-root OWNER/REPOSITORY|. ISSUE_NUMBER" >&2
  exit 64
}

[ "$#" -eq 3 ] || usage

mode=$1
repository=$2
number=$3

case "$mode" in
  status|start|finish|project-status|clean-root) ;;
  *) usage ;;
esac

if [ "$repository" = "." ]; then
  remote=$(git remote get-url origin 2>/dev/null) || {
    echo "query.sh: cannot resolve the current repository's origin" >&2
    exit 69
  }
  case "$remote" in
    git@github.com:*) repository=${remote#git@github.com:} ;;
    https://github.com/*) repository=${remote#https://github.com/} ;;
    ssh://git@github.com/*) repository=${remote#ssh://git@github.com/} ;;
    *)
      echo "query.sh: origin is not a github.com repository: $remote" >&2
      exit 69
      ;;
  esac
  repository=${repository%.git}
fi

case "$repository" in
  */*) ;;
  *) usage ;;
esac

owner=${repository%%/*}
name=${repository#*/}
[ -n "$owner" ] && [ -n "$name" ] || usage
case "$name" in
  */*) usage ;;
esac

case "$number" in
  ''|*[!0-9]*) usage ;;
esac
[ "$number" -gt 0 ] || usage

script_directory=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
query="$script_directory/../references/$mode.graphql"
[ -r "$query" ] || {
  echo "query.sh: missing query: $query" >&2
  exit 66
}

set -- gh api graphql -F "owner=$owner" -F "name=$name" -F "number=$number"
if [ "$mode" != project-status ]; then
  exec "$@" -F "query=@$query"
fi

# Retry only schema validation errors for the optional native status fields.
# An access error or network failure must never look like an unsupported API.
diagnostics=$(mktemp "${TMPDIR:-/tmp}/gh-issue-query.XXXXXX")
trap 'rm -f "$diagnostics"' EXIT HUP INT TERM
if result=$("$@" -F "query=@$query" 2>"$diagnostics"); then
  printf '%s\n' "$result"
  exit 0
fi
if printf '%s\n' "$result" | jq -e '
  (.errors | length) > 0 and all(.errors[].extensions;
    .code == "undefinedField" and
    ((.typeName == "Issue" and (.fieldName == "status" or .fieldName == "viewerCanSetStatus"))
      or (.typeName == "Repository" and .fieldName == "planningStatuses")))' >/dev/null 2>&1; then
  legacy=$(sed '/^  \.\.\.NativeStatus$/d; /^fragment NativeStatus on Issue/,$d' "$query")
  "$@" -f "query=$legacy"
  exit 0
fi
cat "$diagnostics" >&2
printf '%s\n' "$result" >&2
exit 1
