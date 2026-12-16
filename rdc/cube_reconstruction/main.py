"""Interactive CLI script for paired-view stockpile corner reconstruction."""

import json
import logging
import os
from pathlib import Path

import cv2
import matplotlib.pyplot as plt
import numpy as np

try:
    from .image_loader import ImageLoader
    from .image_processor import ImageProcessor
    from .reconstruction import CubeReconstructor
    from .visualization import CubeVisualizer
except ImportError:
    from image_loader import ImageLoader
    from image_processor import ImageProcessor
    from reconstruction import CubeReconstructor
    from visualization import CubeVisualizer


def setup_logging():
    """Configure root console logging for CLI execution."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(levelname)s - %(message)s",
    )


def save_results(results, output_file):
    """Write measurement results list to a JSON file, creating parent dirs if needed."""
    out_path = Path(output_file)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8") as f:
        json.dump(results, f, indent=4)


def get_valid_directory():
    """Prompt the user until an existing image directory path is entered."""
    while True:
        dir_path = input("Please enter the path to your image directory: ").strip()
        dir_path = dir_path.strip("\"'")
        dir_path = os.path.abspath(dir_path)

        if os.path.exists(dir_path) and os.path.isdir(dir_path):
            return dir_path

        print(f"Directory not found: {dir_path}")
        print("Please try again with a valid directory path.")


def main():
    """Run the interactive paired-image volume estimation loop."""
    setup_logging()

    print("\n=== Stockpile Volume Measurement System ===")
    print("\nInstructions:")
    print("1. Enter the path to your images directory when prompted")
    print("2. Images should be paired as 'top' and 'front' views")
    print("3. Press any key (or Enter in headless mode) to process next pair")
    print("4. Press 'q' to quit\n")

    image_dir = get_valid_directory()
    logging.info(f"Using image directory: {image_dir}")

    # Default OpenCV-only mode avoids optional PyTorch/TorchVision runtime overhead.
    image_loader = ImageLoader(image_dir)
    processor = ImageProcessor(enable_dl=False)
    visualizer = CubeVisualizer()

    # Identity calibration placeholder for standalone CLI geometric demo.
    top_matrix = np.eye(3)
    front_matrix = np.eye(3)
    reconstructor = CubeReconstructor(top_matrix, front_matrix)

    output_dir = Path("output")
    output_dir.mkdir(parents=True, exist_ok=True)
    results = []

    while True:
        top_frame, front_frame = image_loader.get_next_pair()
        if top_frame is None or front_frame is None:
            break

        plt.figure(figsize=(15, 5))

        plt.subplot(131)
        plt.imshow(cv2.cvtColor(top_frame, cv2.COLOR_BGR2RGB))
        plt.title("Top View")

        plt.subplot(132)
        plt.imshow(cv2.cvtColor(front_frame, cv2.COLOR_BGR2RGB))
        plt.title("Front View")

        top_processed = processor.preprocess_image(top_frame)
        front_processed = processor.preprocess_image(front_frame)

        top_corners = processor.detect_corners(top_processed)
        front_corners = processor.detect_corners(front_processed)

        if top_corners is not None and front_corners is not None:
            top_corners = processor.sort_corners(top_corners)
            front_corners = processor.sort_corners(front_corners)

            corners_3d = []
            for top_corner, front_corner in zip(top_corners, front_corners):
                corner_3d = reconstructor.reconstruct_corner(top_corner, front_corner)
                corners_3d.append(corner_3d)

            corners_3d = np.array(corners_3d)
            volume = reconstructor.calculate_volume(corners_3d)

            plt.subplot(133, projection="3d")
            visualizer.plot_cube(corners_3d, volume)

            pair_index = image_loader.current_index - 1
            results.append(
                {
                    "image_index": pair_index,
                    "volume": float(volume),
                    "corners_3d": corners_3d.tolist(),
                }
            )

            plt.tight_layout()
            # Save artifacts before plt.show() so non-interactive backends preserve the figure.
            output_prefix = output_dir / f"processed_{pair_index}"
            plt.savefig(f"{output_prefix}_3d.png")
            cv2.imwrite(f"{output_prefix}_top.jpg", top_frame)
            cv2.imwrite(f"{output_prefix}_front.jpg", front_frame)

            plt.show()

            try:
                key = cv2.waitKey(0)
                if key == ord("q"):
                    break
            except cv2.error:
                # Fallback cleanly when running with opencv-python-headless.
                if input("Press Enter to continue or 'q' to quit: ").strip().lower() == "q":
                    break

        plt.close("all")

    try:
        cv2.destroyAllWindows()
    except cv2.error:
        pass

    volumes_file = output_dir / "volumes.json"
    save_results(results, volumes_file)
    logging.info(f"Processing complete. Results saved to {volumes_file}")


if __name__ == "__main__":
    main()
