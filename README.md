# device-data

```
devices/<manufacturer>.json
chipsets/<manufacturer>.json
```

## Device fields

| Field | Description | Example |
| --- | --- | --- |
| `brand` | Retail brand (file-level) | `Samsung` |
| `devices` | Device records (file-level) | Array |
| `model` | Model identifier | `SM-S928N` |
| `codename` | Device codename | `e3q` |
| `name` | Marketing name | `Galaxy S24 Ultra` |
| `source` | Data origin | `google-play` or `manual` |

Unavailable identifiers are empty strings.

## Chipset fields

| Field | Description | Example |
| --- | --- | --- |
| `brand` | Brand (file-level) | `Qualcomm` |
| `chipsets` | Chipset records (file-level) | Array |
| `model` | Chipset identifier | `SM8650` |
| `name` | Chipset name | `Snapdragon 8 Gen 3` |
| `source` | Data origin | `manual`, `catalog`, or `android-kernel` |

## Update

```sh
python3 update-google-play.py
python3 update-chipsets.py
```

[Data sources](SOURCES.md)
