#!/usr/bin/env bash
# Compare the value and exit status of the exact assignment in pyenv-which.
set -u

cases=0
plain_differences=0
normalized_differences=0
absolute_normalized_differences=0
guarded_differences=0

check_operand() {
  local path=$1 ref ref_status plain normalized trimmed guarded guarded_status
  ref=$(basename "$path" 2>/dev/null)
  ref_status=$?

  plain=${path##*/}
  trimmed=$path
  while [[ $trimmed == ?*/ ]]; do trimmed=${trimmed%/}; done
  if [[ $trimmed == / ]]; then normalized=/; else normalized=${trimmed##*/}; fi
  while [[ $normalized == *$'\n' ]]; do normalized=${normalized%$'\n'}; done

  case $path in
    [!/]*|*/|*\\*|*$'\n') guarded=$(basename "$path" 2>/dev/null); guarded_status=$? ;;
    *) guarded=${path##*/}; guarded_status=0 ;;
  esac
  cases=$((cases + 1))
  if [[ $plain != "$ref" || $ref_status != 0 ]]; then
    plain_differences=$((plain_differences + 1))
  fi
  if [[ $normalized != "$ref" || $ref_status != 0 ]]; then
    normalized_differences=$((normalized_differences + 1))
    if [[ $path == /* ]]; then
      absolute_normalized_differences=$((absolute_normalized_differences + 1))
    fi
  fi
  if [[ $guarded != "$ref" || $guarded_status != "$ref_status" ]]; then
    printf 'guarded mismatch: path=%q baseline=(%q,%s) guarded=(%q,%s)\n' \
      "$path" "$ref" "$ref_status" "$guarded" "$guarded_status" >&2
    guarded_differences=$((guarded_differences + 1))
  fi
}

for value in / // /// . .. name -relative/versions/v 'C:env' 'C:/root/env' '\\server\share\env'; do check_operand "$value"; done
for prefix in /versions/ //versions// ./versions/ 'space []/versions/' '-root/versions/'; do
  for leaf in 3.12.5 '3.12/envs/a b' '.hidden' '-x' . .. 'x[]*?' 'x\y' 'café' \
      $'x\ny' $'x\n' $'x\n\n' $'\n' $'\377x'; do
    for suffix in '' / /// $'\n' $'\n/'; do check_operand "$prefix$leaf$suffix"; done
  done
done
printf 'bash=%s locale=%s operands=%d plain_mismatches=%d normalized_mismatches=%d absolute_normalized_mismatches=%d guarded_mismatches=%d\n' \
  "$BASH_VERSION" "${LC_ALL:-unset}" "$cases" "$plain_differences" "$normalized_differences" \
  "$absolute_normalized_differences" "$guarded_differences"
[[ $plain_differences -gt 0 && $guarded_differences -eq 0 ]]
