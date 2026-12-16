import os
import sys
import logging
from pathlib import Path

def setup_environment():
    # Setup logging
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )

    # Ensure using virtual environment
    venv_path = Path(__file__).resolve().parent.parent / ".venv-313" / "Scripts" / "python.exe"
    if not os.environ.get("VIRTUAL_ENV") and venv_path.exists():
        import subprocess
        subprocess.call([str(venv_path), __file__])
        sys.exit(0)

    # Add the cube_reconstruction directory to Python path
    cube_path = Path(__file__).parent / 'cube_reconstruction'
    if cube_path.exists():
        sys.path.append(str(cube_path))

    # Create required directories
    os.makedirs("data/input_images", exist_ok=True)
    os.makedirs("data/output", exist_ok=True)
    os.makedirs("data/models", exist_ok=True)
    os.makedirs("media/pile_images", exist_ok=True)
    os.makedirs("media/results", exist_ok=True)

if __name__ == "__main__":
    try:
        setup_environment()
        
        # Import and run main after environment setup
        from src.main import main
        main()
    except Exception as e:
        logging.error(f"Failed to run measurement system: {str(e)}")
        raise
