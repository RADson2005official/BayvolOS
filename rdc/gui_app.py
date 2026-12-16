"""
Stockpile Volume Measurement System - Desktop GUI Application

This application provides a graphical user interface for the Stockpile Volume Measurement System,
integrating the enhanced pipeline with stereo vision, depth-aware segmentation,
and validation metrics.
"""

import os
import sys
import logging
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from tkinter.scrolledtext import ScrolledText
import threading
import queue
import cv2
import numpy as np
import matplotlib.pyplot as plt
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from pathlib import Path
import json
import time

# Ensure src directory is in Python path
src_path = Path(__file__).parent / "src"
if str(src_path) not in sys.path:
    sys.path.append(str(src_path))

# Import required modules
from utils.image_loader import ImageLoader
from core.image_processor import ImageProcessor
from core.reconstruction import CubeReconstructor
from visualization.visualizer import CubeVisualizer

# Import enhanced modules
try:
    from core.enhanced_pipeline import EnhancedPipeline
    from core.stereo_vision import StereoVisionProcessor
    from core.depth_aware_segmentation import DepthAwareSegmentation
    from core.validation import ValidationMetrics, GroundTruthManager
    from utils.thermal_calibration import ThermalCalibrationCompensator
    from utils.synthetic_data_generator import PileSynthesizer
    ENHANCED_MODULES_AVAILABLE = True
except ImportError as e:
    print(f"Enhanced modules not fully available: {e}")
    ENHANCED_MODULES_AVAILABLE = False


class RedirectText:
    """Class to redirect stdout to a tkinter widget"""
    def __init__(self, text_widget):
        self.text_widget = text_widget
        self.queue = queue.Queue()
        self.update_interval = 100  # ms
        self.text_widget.after(self.update_interval, self.update_widget)
        
    def write(self, string):
        self.queue.put(string)
        
    def flush(self):
        pass
        
    def update_widget(self):
        try:
            while True:
                line = self.queue.get_nowait()
                self.text_widget.configure(state='normal')
                self.text_widget.insert('end', line)
                self.text_widget.see('end')
                self.text_widget.configure(state='disabled')
                self.queue.task_done()
        except queue.Empty:
            pass
        self.text_widget.after(self.update_interval, self.update_widget)


class StockpileVolumeCalculatorApp:
    """Main application class for the Stockpile Volume Measurement System GUI"""
    def __init__(self, root):
        """Initialize the application"""
        self.root = root
        self.root.title("Stockpile Volume Measurement System")
        self.root.geometry("1280x800")
        self.root.minsize(1024, 768)
        
        # Set up logging
        logging.basicConfig(
            level=logging.INFO,
            format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
        )
        
        # Create required directories
        self.setup_directories()
        
        # Variables for storing state
        self.current_top_image = None
        self.current_front_image = None
        self.current_top_path = ""
        self.current_front_path = ""
        self.results = []
        self.pipeline_mode = tk.StringVar(value="enhanced" if ENHANCED_MODULES_AVAILABLE else "original")
        self.temperature = tk.DoubleVar(value=20.0)  # Default temperature in Celsius
        self.calibration_file = tk.StringVar(value="")
        self.thermal_model_file = tk.StringVar(value="")
        self.use_stereo = tk.BooleanVar(value=False)
        self.use_depth_aware = tk.BooleanVar(value=True)
        self.enable_validation = tk.BooleanVar(value=True)
        self.synthetic_count = tk.IntVar(value=10)
        
        # Initialize components but don't create them yet (will be done when needed)
        self.processor = None
        self.reconstructor = None
        self.visualizer = None
        self.enhanced_pipeline = None
        
        # Build UI
        self.build_ui()
        
        # Initial setup
        self.update_status("Application initialized. Please upload top and front view images.")
    
    def setup_directories(self):
        """Create required directories for the application"""
        directories = [
            "data/input_images",
            "data/output",
            "data/models",
            "data/calibration",
            "data/validation",
            "data/synthetic_data"
        ]
        
        for directory in directories:
            os.makedirs(directory, exist_ok=True)
    
    def build_ui(self):
        """Build the user interface components"""
        # Create main frame with padding
        main_frame = ttk.Frame(self.root, padding="10")
        main_frame.pack(fill=tk.BOTH, expand=True)
        
        # Create top control frame
        control_frame = ttk.Frame(main_frame)
        control_frame.pack(fill=tk.X, padx=5, pady=5)
        
        # Image upload buttons
        ttk.Button(control_frame, text="Upload Top View Image", 
                  command=self.upload_top_image).pack(side=tk.LEFT, padx=5)
        ttk.Button(control_frame, text="Upload Front View Image", 
                  command=self.upload_front_image).pack(side=tk.LEFT, padx=5)
        ttk.Button(control_frame, text="Process Images", 
                  command=self.process_current_pair).pack(side=tk.LEFT, padx=5)
        
        # Create main content frame
        content_frame = ttk.Frame(main_frame)
        content_frame.pack(fill=tk.BOTH, expand=True, pady=10)
        
        # Left side: Image navigation and display
        left_frame = ttk.LabelFrame(content_frame, text="Image Processing")
        left_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=5)
        
        # Image display
        img_display_frame = ttk.Frame(left_frame)
        img_display_frame.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        
        # Top view frame
        top_frame = ttk.LabelFrame(img_display_frame, text="Top View")
        top_frame.grid(row=0, column=0, sticky="nsew", padx=5, pady=5)
        self.top_canvas = tk.Canvas(top_frame, bg="lightgray", width=400, height=300)
        self.top_canvas.pack(fill=tk.BOTH, expand=True)
        
        # Front view frame
        front_frame = ttk.LabelFrame(img_display_frame, text="Front View")
        front_frame.grid(row=0, column=1, sticky="nsew", padx=5, pady=5)
        self.front_canvas = tk.Canvas(front_frame, bg="lightgray", width=400, height=300)
        self.front_canvas.pack(fill=tk.BOTH, expand=True)
        
        # Configure grid weights
        img_display_frame.grid_columnconfigure(0, weight=1)
        img_display_frame.grid_columnconfigure(1, weight=1)
        img_display_frame.grid_rowconfigure(0, weight=1)
        
        # Right side: Pipeline controls, results, visualization
        right_frame = ttk.LabelFrame(content_frame, text="Processing & Results")
        right_frame.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True, padx=5)
        
        # Output and results notebook
        notebook = ttk.Notebook(right_frame)
        notebook.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        
        # Tab 1: Pipeline Settings
        settings_frame = ttk.Frame(notebook)
        notebook.add(settings_frame, text="Pipeline Settings")
        
        # Pipeline mode selection
        pipeline_frame = ttk.LabelFrame(settings_frame, text="Processing Pipeline")
        pipeline_frame.pack(fill=tk.X, padx=10, pady=5)
        
        ttk.Radiobutton(pipeline_frame, text="Original Pipeline", 
                       variable=self.pipeline_mode, value="original").pack(anchor=tk.W, padx=20, pady=2)
        ttk.Radiobutton(pipeline_frame, text="Enhanced Pipeline", 
                       variable=self.pipeline_mode, value="enhanced",
                       state="normal" if ENHANCED_MODULES_AVAILABLE else "disabled").pack(anchor=tk.W, padx=20, pady=2)
        
        # Enhanced settings
        if ENHANCED_MODULES_AVAILABLE:
            enhanced_frame = ttk.LabelFrame(settings_frame, text="Enhanced Pipeline Settings")
            enhanced_frame.pack(fill=tk.X, padx=10, pady=5)
            
            # Checkboxes for features
            ttk.Checkbutton(enhanced_frame, text="Use Stereo Vision", 
                           variable=self.use_stereo).pack(anchor=tk.W, padx=20, pady=2)
            ttk.Checkbutton(enhanced_frame, text="Use Depth-Aware Segmentation", 
                           variable=self.use_depth_aware).pack(anchor=tk.W, padx=20, pady=2)
            ttk.Checkbutton(enhanced_frame, text="Enable Validation Metrics", 
                           variable=self.enable_validation).pack(anchor=tk.W, padx=20, pady=2)
            
            # Temperature input
            temp_frame = ttk.Frame(enhanced_frame)
            temp_frame.pack(fill=tk.X, padx=20, pady=2)
            ttk.Label(temp_frame, text="Temperature (°C):").pack(side=tk.LEFT)
            ttk.Entry(temp_frame, textvariable=self.temperature, width=10).pack(side=tk.LEFT, padx=5)
            
            # Calibration file selection
            calib_frame = ttk.Frame(enhanced_frame)
            calib_frame.pack(fill=tk.X, padx=20, pady=2)
            ttk.Label(calib_frame, text="Calibration File:").pack(side=tk.LEFT)
            ttk.Entry(calib_frame, textvariable=self.calibration_file, width=30).pack(side=tk.LEFT, padx=5, fill=tk.X, expand=True)
            ttk.Button(calib_frame, text="Browse...", 
                      command=lambda: self.select_file(self.calibration_file, [("NPZ files", "*.npz"), ("JSON files", "*.json")])).pack(side=tk.LEFT)
            
            # Thermal model file selection
            thermal_frame = ttk.Frame(enhanced_frame)
            thermal_frame.pack(fill=tk.X, padx=20, pady=2)
            ttk.Label(thermal_frame, text="Thermal Model:").pack(side=tk.LEFT)
            ttk.Entry(thermal_frame, textvariable=self.thermal_model_file, width=30).pack(side=tk.LEFT, padx=5, fill=tk.X, expand=True)
            ttk.Button(thermal_frame, text="Browse...", 
                      command=lambda: self.select_file(self.thermal_model_file, [("JSON files", "*.json")])).pack(side=tk.LEFT)
            
            # Synthetic data generation
            synthetic_frame = ttk.LabelFrame(settings_frame, text="Synthetic Data Generation")
            synthetic_frame.pack(fill=tk.X, padx=10, pady=5)
            
            ttk.Label(synthetic_frame, text="Number of samples:").pack(side=tk.LEFT, padx=20)
            ttk.Entry(synthetic_frame, textvariable=self.synthetic_count, width=10).pack(side=tk.LEFT, padx=5)
            ttk.Button(synthetic_frame, text="Generate Data", 
                      command=self.generate_synthetic_data).pack(side=tk.LEFT, padx=5)
        
        # Tab 2: 3D Visualization
        visualization_frame = ttk.Frame(notebook)
        notebook.add(visualization_frame, text="3D Visualization")
        
        # Matplotlib figure for 3D visualization
        self.fig = plt.Figure(figsize=(6, 4), dpi=100)
        self.canvas = FigureCanvasTkAgg(self.fig, master=visualization_frame)
        self.canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
        
        # Tab 3: Results
        results_frame = ttk.Frame(notebook)
        notebook.add(results_frame, text="Results")
        
        # Results table
        self.results_tree = ttk.Treeview(results_frame, columns=("volume", "timestamp"), show="headings")
        self.results_tree.heading("volume", text="Volume (m³)")
        self.results_tree.heading("timestamp", text="Timestamp")
        self.results_tree.column("volume", width=100)
        self.results_tree.column("timestamp", width=150)
        self.results_tree.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        
        # Tab 4: Console Output
        console_frame = ttk.Frame(notebook)
        notebook.add(console_frame, text="Console")
        
        # Console output
        self.console = ScrolledText(console_frame, height=15)
        self.console.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        self.console.configure(state='disabled')
        
        # Redirect stdout to console
        self.stdout_redirect = RedirectText(self.console)
        sys.stdout = self.stdout_redirect
        
        # Status bar
        self.status_var = tk.StringVar()
        self.status_bar = ttk.Label(main_frame, textvariable=self.status_var, relief=tk.SUNKEN, anchor=tk.W)
        self.status_bar.pack(fill=tk.X, padx=5, pady=5)
    
    def select_file(self, string_var, file_types):
        """Open file selection dialog"""
        file_path = filedialog.askopenfilename(
            title="Select File",
            filetypes=file_types
        )
        if file_path:
            string_var.set(file_path)

    def upload_top_image(self):
        """Upload top view image"""
        file_path = filedialog.askopenfilename(
            title="Select Top View Image",
            filetypes=[
                ("Image files", "*.jpg *.jpeg *.png *.bmp *.tiff"),
                ("All files", "*.*")
            ]
        )
        if file_path:
            try:
                self.current_top_path = file_path
                self.current_top_image = cv2.imread(file_path)
                
                if self.current_top_image is None:
                    raise ValueError("Failed to load image")
                
                self.display_image(self.current_top_image, self.top_canvas, "Top View")
                self.update_status(f"Top view image loaded: {os.path.basename(file_path)}")
            except Exception as e:
                messagebox.showerror("Error", f"Failed to load top view image: {str(e)}")
                logging.error(f"Error loading top view image: {str(e)}")

    def upload_front_image(self):
        """Upload front view image"""
        file_path = filedialog.askopenfilename(
            title="Select Front View Image",
            filetypes=[
                ("Image files", "*.jpg *.jpeg *.png *.bmp *.tiff"),
                ("All files", "*.*")
            ]
        )
        if file_path:
            try:
                self.current_front_path = file_path
                self.current_front_image = cv2.imread(file_path)
                
                if self.current_front_image is None:
                    raise ValueError("Failed to load image")
                
                self.display_image(self.current_front_image, self.front_canvas, "Front View")
                self.update_status(f"Front view image loaded: {os.path.basename(file_path)}")
            except Exception as e:
                messagebox.showerror("Error", f"Failed to load front view image: {str(e)}")
                logging.error(f"Error loading front view image: {str(e)}")
    
    def display_image(self, img, canvas, title):
        """Display an image on a canvas"""
        # Clear canvas
        canvas.delete("all")
        
        # Resize image to fit canvas
        canvas_width = canvas.winfo_width()
        canvas_height = canvas.winfo_height()
        
        # Use default size if canvas is not yet drawn
        if canvas_width <= 1:
            canvas_width = 400
        if canvas_height <= 1:
            canvas_height = 300
        
        img_height, img_width = img.shape[:2]
        scale = min(canvas_width / img_width, canvas_height / img_height)
        
        if scale < 1:
            new_width = int(img_width * scale)
            new_height = int(img_height * scale)
            img_resized = cv2.resize(img, (new_width, new_height))
        else:
            img_resized = img
        
        # Convert to RGB for display
        img_display = cv2.cvtColor(img_resized, cv2.COLOR_BGR2RGB)
        
        # Convert to PhotoImage
        from PIL import Image, ImageTk
        pil_img = Image.fromarray(img_display)
        img_tk = ImageTk.PhotoImage(image=pil_img)
        
        # Keep a reference to prevent garbage collection
        canvas.image = img_tk
        
        # Display image
        canvas.config(width=img_resized.shape[1], height=img_resized.shape[0])
        canvas.create_image(0, 0, anchor=tk.NW, image=img_tk)
        
        # Update canvas title
        canvas.master.config(text=f"{title} ({img_width}x{img_height})")
    
    def init_pipeline(self):
        """Initialize processing pipeline based on selected mode"""
        if self.processor is None:
            self.processor = ImageProcessor()
        
        if self.reconstructor is None:
            self.reconstructor = CubeReconstructor()
        
        if self.visualizer is None:
            self.visualizer = CubeVisualizer()
        
        # Initialize enhanced pipeline if selected
        if self.pipeline_mode.get() == "enhanced" and ENHANCED_MODULES_AVAILABLE:
            self.enhanced_pipeline = EnhancedPipeline(
                use_stereo=self.use_stereo.get(),
                use_depth_aware=self.use_depth_aware.get(),
                enable_validation=self.enable_validation.get(),
                calibration_file=self.calibration_file.get() if self.calibration_file.get() else None,
                thermal_model_file=self.thermal_model_file.get() if self.thermal_model_file.get() else None,
                temperature=self.temperature.get() if self.temperature.get() else None
            )
    
    def process_current_pair(self):
        """Process the current image pair"""
        if self.current_top_image is None or self.current_front_image is None:
            messagebox.showwarning("Warning", "Please upload both top and front view images first.")
            return
        
        try:
            self.init_pipeline()
            self.update_status("Processing current image pair...")
            
            # Process using selected pipeline
            if self.pipeline_mode.get() == "enhanced" and ENHANCED_MODULES_AVAILABLE and self.enhanced_pipeline:
                # Use enhanced pipeline
                result = self.enhanced_pipeline.process_image_pair(
                    self.current_top_image,
                    self.current_front_image
                )
                
                # Visualize results
                self.enhanced_pipeline.visualize_results(
                    self.current_top_image,
                    self.current_front_image,
                    result,
                    show=False
                )
                
                # Extract 3D corners and volume for visualization
                volume = result['volume']
                
                # Update 3D visualization
                if result['corners_3d'] is not None:
                    self.display_3d_model(np.array(result['corners_3d']), volume)
                
            else:
                # Use original pipeline
                # Preprocess images
                top_processed = self.processor.preprocess_image(self.current_top_image.copy())
                front_processed = self.processor.preprocess_image(self.current_front_image.copy())
                
                # Reconstruct 3D model
                corners_3d = self.reconstructor.process_image_pair(top_processed, front_processed)
                
                if corners_3d is not None:
                    volume = self.reconstructor.calculate_volume(corners_3d)
                    
                    # Display 3D model
                    self.display_3d_model(corners_3d, volume)
                    
                    # Store results
                    result = {
                        'volume': float(volume),
                        'corners_3d': corners_3d.tolist(),
                        'timestamp': time.strftime('%Y-%m-%d %H:%M:%S'),
                        'top_path': self.current_top_path,
                        'front_path': self.current_front_path
                    }
                else:
                    messagebox.showinfo("Info", "Failed to reconstruct 3D model from this image pair.")
                    self.update_status("3D reconstruction failed.")
                    return
            
            # Add result to list and update UI
            self.results.append(result)
            self.update_results_tree()
            
            self.update_status(f"Processed image pair. Volume: {result['volume']:.2f} m³")
            
            # Save results
            self.save_results()
            
        except Exception as e:
            messagebox.showerror("Error", f"Processing failed: {str(e)}")
            logging.error(f"Error processing image pair: {str(e)}")
    
    def display_3d_model(self, corners_3d, volume):
        """Display 3D model visualization"""
        # Clear previous plot
        self.fig.clear()
        
        # Create 3D axis
        ax = self.fig.add_subplot(111, projection='3d')
        
        # Plot using visualizer
        self.visualizer.plot_cube(corners_3d, volume, ax=ax)
        
        # Update canvas
        self.canvas.draw()
    
    def update_results_tree(self):
        """Update the results treeview"""
        # Clear previous entries
        for item in self.results_tree.get_children():
            self.results_tree.delete(item)
        
        # Add results
        for result in self.results:
            timestamp = result.get('timestamp', time.strftime('%Y-%m-%d %H:%M:%S'))
            self.results_tree.insert("", tk.END, values=(
                f"{result.get('volume', 0.0):.2f}",
                timestamp
            ))
    
    def save_results(self):
        """Save results to file"""
        if self.results:
            os.makedirs("data/output", exist_ok=True)
            output_file = "data/output/volumes.json"
            
            try:
                with open(output_file, 'w') as f:
                    json.dump(self.results, f, indent=2)
                logging.info(f"Results saved to {output_file}")
            except Exception as e:
                logging.error(f"Failed to save results: {str(e)}")
    
    def generate_synthetic_data(self):
        """Generate synthetic training data"""
        if not ENHANCED_MODULES_AVAILABLE:
            messagebox.showwarning("Warning", "Enhanced modules not available.")
            return
        
        try:
            count = self.synthetic_count.get()
            if count <= 0:
                messagebox.showwarning("Warning", "Please enter a positive number of samples.")
                return
            
            # Create a progress dialog
            progress_window = tk.Toplevel(self.root)
            progress_window.title("Generating Synthetic Data")
            progress_window.geometry("400x150")
            progress_window.transient(self.root)
            progress_window.grab_set()
            
            ttk.Label(progress_window, text=f"Generating {count} synthetic data samples...").pack(pady=10)
            progress = ttk.Progressbar(progress_window, mode="indeterminate")
            progress.pack(fill=tk.X, padx=20, pady=10)
            progress.start()
            
            # Define callback for when generation is complete
            def generation_complete():
                progress.stop()
                progress_window.destroy()
                messagebox.showinfo("Info", f"{count} synthetic data samples generated successfully.")
                
            # Run generation in a separate thread
            def run_generation():
                try:
                    synthesizer = PileSynthesizer(output_dir="data/synthetic_data")
                    synthesizer.generate_dataset(count, visualize=True)
                    self.root.after(0, generation_complete)
                except Exception as e:
                    self.root.after(0, lambda: messagebox.showerror("Error", f"Data generation failed: {str(e)}"))
                    progress_window.destroy()
            
            threading.Thread(target=run_generation).start()
            
        except Exception as e:
            messagebox.showerror("Error", f"Failed to generate synthetic data: {str(e)}")
            logging.error(f"Error generating synthetic data: {str(e)}")
    
    def update_status(self, message):
        """Update status bar message"""
        self.status_var.set(message)
        logging.info(message)


def main():
    """Main entry point"""
    root = tk.Tk()
    app = StockpileVolumeCalculatorApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()