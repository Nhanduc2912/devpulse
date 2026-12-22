"""Shell completion script generators derived from the CLI parser."""

from __future__ import annotations

import argparse

SUPPORTED_SHELLS = ("bash", "zsh", "powershell")


def extract_command_tree(
    parser: argparse.ArgumentParser,
) -> tuple[dict[str, list[str]], dict[str, list[str]]]:
    """Return (subcommands_by_cmd, options_by_path) from an ArgumentParser."""
    subcommands: dict[str, list[str]] = {}
    options: dict[str, list[str]] = {"": []}

    for action in parser._actions:
        options[""].extend(opt for opt in action.option_strings if opt.startswith("--"))
        if isinstance(action, argparse._SubParsersAction):
            for cmd_name, subparser in action.choices.items():
                cmd_opts = [
                    opt
                    for sub_act in subparser._actions
                    for opt in sub_act.option_strings
                    if opt.startswith("--")
                ]
                options[cmd_name] = sorted(set(cmd_opts))
                nested: list[str] = []
                for sub_act in subparser._actions:
                    if isinstance(sub_act, argparse._SubParsersAction):
                        for child_name, child_parser in sub_act.choices.items():
                            nested.append(child_name)
                            child_opts = [
                                opt
                                for c_act in child_parser._actions
                                for opt in c_act.option_strings
                                if opt.startswith("--")
                            ]
                            options[f"{cmd_name}:{child_name}"] = sorted(set(child_opts))
                subcommands[cmd_name] = sorted(nested)

    options[""] = sorted(set(options[""]))
    return subcommands, options


def _bash_completion(
    subcommands: dict[str, list[str]], options: dict[str, list[str]]
) -> str:
    top_commands = " ".join(sorted(subcommands))
    root_opts = " ".join(options.get("", ()))
    sub_cases = "\n".join(
        f"        {cmd})\n            COMPREPLY=( $(compgen -W \"{' '.join(children)}\" -- \"$cur\") )\n            return 0\n            ;;"
        for cmd, children in sorted(subcommands.items())
        if children
    )
    opt_cases_lines: list[str] = []
    for key, opts in sorted(options.items()):
        if not key or not opts:
            continue
        opt_cases_lines.append(
            f"        {key})\n            COMPREPLY=( $(compgen -W \"{' '.join(opts)}\" -- \"$cur\") )\n            return 0\n            ;;"
        )
    opt_cases = "\n".join(opt_cases_lines)
    return f"""# bash completion for devpulse
_devpulse_completions() {{
    local cur cmd sub
    cur="${{COMP_WORDS[COMP_CWORD]}}"
    if [[ $COMP_CWORD -eq 1 ]]; then
        if [[ "$cur" == -* ]]; then
            COMPREPLY=( $(compgen -W "{root_opts}" -- "$cur") )
        else
            COMPREPLY=( $(compgen -W "{top_commands}" -- "$cur") )
        fi
        return 0
    fi
    cmd="${{COMP_WORDS[1]}}"
    if [[ $COMP_CWORD -eq 2 && "$cur" != -* ]]; then
        case "$cmd" in
{sub_cases}
        esac
    fi
    sub="${{COMP_WORDS[2]}}"
    case "$cmd:$sub" in
{opt_cases}
    esac
    case "$cmd" in
{opt_cases}
    esac
}}
complete -F _devpulse_completions devpulse
"""


def _zsh_completion(
    subcommands: dict[str, list[str]], options: dict[str, list[str]]
) -> str:
    top_commands = " ".join(sorted(subcommands))
    root_opts = " ".join(options.get("", ()))
    sub_cases = "\n".join(
        f"        {cmd}) _values 'action' {' '.join(children)} ;;"
        for cmd, children in sorted(subcommands.items())
        if children
    )
    opt_cases = "\n".join(
        f"        {key}) _values 'option' {' '.join(opts)} ;;"
        for key, opts in sorted(options.items())
        if key and opts
    )
    return f"""#compdef devpulse
_devpulse() {{
    local -a commands
    commands=({top_commands})
    if (( CURRENT == 2 )); then
        if [[ "$words[2]" == -* ]]; then
            _values 'option' {root_opts}
        else
            _describe 'command' commands
        fi
        return
    fi
    if (( CURRENT == 3 )) && [[ "$words[3]" != -* ]]; then
        case "$words[2]" in
{sub_cases}
        esac
    fi
    case "$words[2]:$words[3]" in
{opt_cases}
    esac
    case "$words[2]" in
{opt_cases}
    esac
}}
compdef _devpulse devpulse
"""


def _powershell_completion(
    subcommands: dict[str, list[str]], options: dict[str, list[str]]
) -> str:
    ps_map = "\n".join(
        f"        '{cmd}' = @({', '.join(repr(c) for c in children)})"
        for cmd, children in sorted(subcommands.items())
    )
    ps_opts = "\n".join(
        f"        '{key}' = @({', '.join(repr(o) for o in opts)})"
        for key, opts in sorted(options.items())
    )
    top_ps = ", ".join(repr(c) for c in sorted(subcommands))
    return f"""# PowerShell completion for devpulse
Register-ArgumentCompleter -Native -CommandName devpulse -ScriptBlock {{
    param($wordToComplete, $commandAst, $cursorPosition)
    $tokens = $commandAst.CommandElements | ForEach-Object {{ $_.Extent.Text }}
    $top = @({top_ps})
    $subs = @{{
{ps_map}
    }}
    $opts = @{{
{ps_opts}
    }}
    if ($tokens.Count -le 2) {{
        $pool = if ($wordToComplete -like '-*') {{ $opts[''] }} else {{ $top }}
        $pool | Where-Object {{ $_ -like "$wordToComplete*" }} | ForEach-Object {{
            [System.Management.Automation.CompletionResult]::new($_, $_, 'ParameterValue', $_)
        }}
        return
    }}
    $cmd = $tokens[1]
    if ($subs.ContainsKey($cmd) -and $subs[$cmd].Count -gt 0 -and $tokens.Count -le 3 -and -not ($wordToComplete -like '-*')) {{
        $subs[$cmd] | Where-Object {{ $_ -like "$wordToComplete*" }} | ForEach-Object {{
            [System.Management.Automation.CompletionResult]::new($_, $_, 'ParameterValue', $_)
        }}
        return
    }}
    $optKey = if ($tokens.Count -ge 3) {{ "$cmd`:$($tokens[2])" }} else {{ $cmd }}
    $pool = if ($opts.ContainsKey($optKey)) {{ $opts[$optKey] }} elseif ($opts.ContainsKey($cmd)) {{ $opts[$cmd] }} else {{ @() }}
    $pool | Where-Object {{ $_ -like "$wordToComplete*" }} | ForEach-Object {{
        [System.Management.Automation.CompletionResult]::new($_, $_, 'ParameterValue', $_)
    }}
}}
"""


def generate_completion(parser: argparse.ArgumentParser, shell: str) -> str:
    """Generate a shell completion script for bash, zsh, or powershell."""
    if shell not in SUPPORTED_SHELLS:
        raise ValueError(f"Unsupported shell: {shell}")

    subcommands, options = extract_command_tree(parser)
    if shell == "bash":
        return _bash_completion(subcommands, options)
    if shell == "zsh":
        return _zsh_completion(subcommands, options)
    return _powershell_completion(subcommands, options)
