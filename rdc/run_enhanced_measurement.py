"""
Enhanced Stockpile Volume Measurement System

This script runs the enhanced volume measurement pipeline that incorporates
stereo vision, depth-aware segmentation, and validation metrics.

Usage:
    python run_enhanced_measurement.py
"""

import os
import sys
import logging
import argparse
from pathlib import Path

def setup_environment():
    # Setup logging
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )

    # Ensure using virtual environment
    venv_paths = [
        Path(__file__).resolve().parent.parent / ".venv-313" / "Scripts" / "python.exe",
        Path(__file__).parent / ".venv" / "Scripts" / "python.exe",
        Path(__file__).parent / "env" / "Scripts" / "python.exe",
    ]
    
    if not os.environ.get("VIRTUAL_ENV"):
        for venv_path in venv_paths:
            if venv_path.exists():
                import subprocess
                subprocess.call([str(venv_path), __file__] + sys.argv[1:])
                sys.exit(0)

    # Add the src directory to Python path
    src_path = Path(__file__).parent / 'src'
    sys.path.append(str(src_path))

    # Create required directories
    os.makedirs("data/input_images", exist_ok=True)
    os.makedirs("data/output", exist_ok=True)
    os.makedirs("data/models", exist_ok=True)
    os.makedirs("data/calibration", exist_ok=True)
    os.makedirs("data/validation", exist_ok=True)
    os.makedirs("data/synthetic_data", exist_ok=True)

def parse_args():
    """Parse command-line arguments"""
    parser = argparse.ArgumentParser(description="Stockpile Enhanced Volume Measurement System")
    
    parser.add_argument("--image-dir", "-i", type=str,
                       help="Directory containing image pairs")
    parser.add_argument("--output-dir", "-o", type=str, default="data/output",
                       help="Output directory for results")
    parser.add_argument("--calibration", "-c", type=str, 
                       help="Path to camera calibration file")
    parser.add_argument("--temperature", "-t", type=float,
                       help="Current temperature in Celsius (for thermal calibration)")
    parser.add_argument("--disable-stereo", action="store_true",
                       help="Disable stereo vision processing")
    parser.add_argument("--disable-depth", action="store_true",
                       help="Disable depth-aware segmentation")
    parser.add_argument("--disable-validation", action="store_true",
                       help="Disable validation metrics")
    parser.add_argument("--generate-synthetic", "-g", type=int, metavar="COUNT",
                       help="Generate synthetic training data (specify count)")
    parser.add_argument("--compare", action="store_true",
                       help="Run both original and enhanced pipelines for comparison")
    
    return parser.parse_args()

def get_valid_directory(prompt=None):
    """Get a valid directory from user input"""
    if prompt is None:
        prompt = "Enter the path to your images directory: "
    
    while True:
        directory = input(prompt)
        
        # Handle empty input - use default image directory
        if not directory:
            directory = os.path.join("data", "input_images")
            print(f"Using default directory: {directory}")
            
        directory = os.path.abspath(directory)
        if os.path.isdir(directory):
            return directory
        else:
            print(f"Invalid directory: {directory}")

def generate_synthetic_data(count, output_dir="data/synthetic_data"):
    """Generate synthetic training data"""
    from utils.synthetic_data_generator import PileSynthesizer
    
    print(f"\nGenerating {count} synthetic training samples...")
    synthesizer = PileSynthesizer(output_dir=output_dir)
    synthesizer.generate_dataset(count, visualize=True)
    
    print(f"Synthetic data generated in {output_dir}")
    return True

def main():
    # Set up environment
    setup_environment()
    
    # Parse command-line arguments
    args = parse_args()
    
    print("\n=== Stockpile Enhanced Volume Measurement System ===")
    
    # Handle synthetic data generation if requested
    if args.generate_synthetic:
        if generate_synthetic_data(args.generate_synthetic):
            if not args.image_dir:  # Exit if only generating synthetic data
                return
    
    # Get image directory
    image_dir = args.image_dir
    if not image_dir:
        print("\nInstructions:")
        print("1. Enter the path to your images directory when prompted")
        print("2. Images should be paired as 'top' and 'front' views")
        print("3. Press any key to process next pair")
        print("4. Press 'q' to quit\n")
        image_dir = get_valid_directory()
    
    logging.info(f"Using image directory: {image_dir}")
    
    # Import required modules after environment setup
    from utils.image_loader import ImageLoader
    from core.enhanced_pipeline import EnhancedPipeline
    
    # Initialize image loader
    image_loader = ImageLoader(image_dir)
    
    # Initialize enhanced pipeline
    enhanced_pipeline = EnhancedPipeline(
        use_stereo=not args.disable_stereo,
        use_depth_aware=not args.disable_depth,
        enable_validation=not args.disable_validation,
        calibration_file=args.calibration,
        temperature=args.temperature
    )
    
    # Run the enhanced pipeline
    output_dir = args.output_dir
    try:
        # Process images
        enhanced_pipeline.process_images(image_loader, output_dir=output_dir)
        
        # Run original pipeline for comparison if requested
        if args.compare:
            print("\nRunning original pipeline for comparison...")
            from src.main import process_images
            from core.image_processor import ImageProcessor
            from core.reconstruction import CubeReconstructor
            from visualization.visualizer import CubeVisualizer
            
            # Reset image loader
            image_loader = ImageLoader(image_dir)
            
            # Run original pipeline
            process_images(
                image_loader, 
                ImageProcessor(), 
                CubeReconstructor(), 
                CubeVisualizer()
            )
            
            print("\nComparison complete. Check output directories for results.")
            
    except Exception as e:
        logging.error(f"Error processing images: {str(e)}")
        raise

if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        logging.error(f"Failed to run enhanced measurement system: {str(e)}")
        raise