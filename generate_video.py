#!/usr/bin/env python3
"""
generate_video.py — CLI for the Veo 3.1 video generator.
Uses the same core logic as the FastAPI server (generator.py).
"""

import argparse
import sys
from pathlib import Path

from generator import (
    VALID_DURATIONS,
    VALID_RATIOS,
    VALID_RESOLUTIONS,
    VIDEO_TYPES,
    VideoRequest,
    load_image_from_path,
    run_generation,
)

try:
    from rich.console import Console
    from rich.panel import Panel
    from rich.progress import Progress, SpinnerColumn, TextColumn, TimeElapsedColumn
    from rich.table import Table
    HAS_RICH = True
    console = Console()
except ImportError:
    HAS_RICH = False
    console = None


def log(msg: str) -> None:
    if HAS_RICH:
        console.print(msg)
    else:
        # Strip rich markup for plain output
        import re
        print(re.sub(r"\[.*?\]", "", msg))


def print_banner() -> None:
    if HAS_RICH:
        console.print(Panel.fit(
            "[bold cyan]🎬  Google Gemini Veo 3.1 Video Generator[/bold cyan]\n"
            "[dim]Ads · UGC · Product Videos[/dim]",
            border_style="cyan",
        ))
    else:
        print("=" * 55)
        print("  Google Gemini Veo 3.1 Video Generator")
        print("  Ads · UGC · Product Videos")
        print("=" * 55)


def print_config(args) -> None:
    if not HAS_RICH:
        print(f"\ntype={args.type} | {args.duration}s | "
              f"{args.resolution} | {args.aspect_ratio} | "
              f"image={'yes' if args.image else 'no'}\n")
        return
    table = Table(title="Generation Config", show_header=False, border_style="dim")
    table.add_column("Parameter", style="bold")
    table.add_column("Value",     style="cyan")
    table.add_row("Video type",   args.type.upper())
    table.add_row("Duration",     f"{args.duration}s")
    table.add_row("Aspect ratio", args.aspect_ratio)
    table.add_row("Resolution",   args.resolution)
    table.add_row("Audio",        "✓ Enabled")
    table.add_row("Image input",  Path(args.image).name if args.image else "None")
    console.print(table)


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="generate_video",
        description="Generate videos using Google Gemini Veo 3.1.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python generate_video.py -p "A sleek smartwatch on a wrist" -t ads
  python generate_video.py -p "Luxury perfume bottle" -t product -i ref.png --duration 16 --resolution 1080p
  python generate_video.py -p "Unboxing headphones" -t ugc --aspect-ratio 9:16
  python generate_video.py -p "EV in mountains" -t ads --duration 24 --resolution 4k
        """,
    )
    parser.add_argument("-p", "--prompt",       required=True)
    parser.add_argument("-t", "--type",         required=True, choices=list(VIDEO_TYPES))
    parser.add_argument("-i", "--image",        default=None,  metavar="FILE")
    parser.add_argument("--duration",           type=int, default=8,
                        choices=list(VALID_DURATIONS), metavar="{8,16,24}")
    parser.add_argument("--aspect-ratio",       default="16:9",
                        choices=list(VALID_RATIOS), dest="aspect_ratio")
    parser.add_argument("--resolution",         default="720p",
                        choices=list(VALID_RESOLUTIONS), metavar="{720p,1080p,4k}")
    parser.add_argument("--output-dir",         default="./videos", dest="output_dir")
    args = parser.parse_args()

    print_banner()
    print_config(args)

    # Load image if provided
    image_bytes, image_mime = None, None
    if args.image:
        log(f"[bold]Loading image:[/bold] {args.image}")
        image_bytes, image_mime = load_image_from_path(args.image)
        log("[green]✓ Image loaded[/green]")

    req = VideoRequest(
        prompt       = args.prompt,
        video_type   = args.type,
        duration     = args.duration,
        resolution   = args.resolution,
        aspect_ratio = args.aspect_ratio,
        image_bytes  = image_bytes,
        image_mime   = image_mime,
        output_dir   = args.output_dir,
    )

    log("\n[bold cyan]Submitting job…[/bold cyan]")

    try:
        saved = run_generation(req)
    except Exception as exc:
        log(f"[bold red]Error:[/bold red] {exc}")
        sys.exit(1)

    if HAS_RICH:
        console.print(Panel(
            "\n".join(f"[green]✓[/green] {p}" for p in saved),
            title="[bold green]🎉 Done[/bold green]",
            border_style="green",
        ))
    else:
        print("\n✓ Generated:")
        for p in saved:
            print(f"  → {p}")


if __name__ == "__main__":
    main()