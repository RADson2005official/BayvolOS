from setuptools import setup, find_packages

setup(
    name="stockpile-volume-measurement",
    version="2.0.0",
    packages=find_packages(),
    install_requires=[
        "Flask>=3.0.0",
        "waitress>=3.0.0",
        "opencv-python-headless>=4.8.0",
        "numpy>=1.24.0",
        "scipy>=1.10.0",
        "scikit-image>=0.21.0",
        "matplotlib>=3.7.0",
        "Pillow>=10.0.0",
        "boto3>=1.34.0",
    ],
    python_requires=">=3.10",
    author="Stockpile Volume Measurement Contributors",
    description="Dual-view stockpile volume measurement system using computer vision and 3D wave-surface reconstruction",
    keywords="computer-vision, stockpile-volume, volume-measurement, 3d-reconstruction, flask",
)
