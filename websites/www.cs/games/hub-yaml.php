<?php
// The YAML subset a game's metadata.yaml uses, read without a yaml extension
// (the host has none). The Games hub reads it on the host, where the kit is
// not deployed, through games/hub-yaml.php: a copy of this file, kept the same
// by tests/php/GamesHubTest.php. Edit games/_kit/php/yaml.php, never the copy.
declare(strict_types=1);

// A library, never an endpoint.
if ((get_included_files()[0] ?? '') === __FILE__) {
    http_response_code(404);
    exit;
}

// The kit's file and the hub's copy meet in one process when a tool loads both.
if (!function_exists('kit_parse_yaml')) {
    /**
     * Top-level `key: value` lines, `#` comments, single- or double-quoted
     * scalars, and `key: >` folded blocks (indented lines joined with spaces).
     * Every value comes back as a string.
     *
     * @return array{0: array<string, string>, 1: ?string} [data, error]
     */
    function kit_parse_yaml(string $text): array
    {
        $data = [];
        $lines = preg_split('/\r\n|\r|\n/', $text);
        $count = count($lines);
        for ($i = 0; $i < $count; $i++) {
            $line = $lines[$i];
            $trimmed = trim($line);
            if ($trimmed === '' || $trimmed[0] === '#') {
                continue;
            }
            $num = $i + 1;
            if (!preg_match('/^([A-Za-z_][A-Za-z0-9_]*):(?:\s+(.*))?$/', rtrim($line), $m)) {
                return [[], "line $num: expected `key: value` starting at column 1"];
            }
            $key = $m[1];
            if (array_key_exists($key, $data)) {
                return [[], "line $num: `$key` appears twice"];
            }
            $raw = trim($m[2] ?? '');

            if ($raw === '>' || $raw === '>-') {
                $parts = [];
                while ($i + 1 < $count && ($lines[$i + 1] === '' || preg_match('/^\s/', $lines[$i + 1]))) {
                    $i++;
                    if (trim($lines[$i]) !== '') {
                        $parts[] = trim($lines[$i]);
                    }
                }
                $data[$key] = implode(' ', $parts);
                continue;
            }

            $quote = $raw[0] ?? '';
            if ($quote === '"' || $quote === "'") {
                $end = strpos($raw, $quote, 1);
                if ($end === false) {
                    return [[], "line $num: `$key` has an unclosed $quote"];
                }
                $rest = trim(substr($raw, $end + 1));
                if ($rest !== '' && $rest[0] !== '#') {
                    return [[], "line $num: unexpected text after the quoted `$key`"];
                }
                $data[$key] = substr($raw, 1, $end - 1);
                continue;
            }

            $cut = strpos($raw, ' #');
            $data[$key] = $cut === false ? $raw : rtrim(substr($raw, 0, $cut));
        }
        return [$data, null];
    }
}
