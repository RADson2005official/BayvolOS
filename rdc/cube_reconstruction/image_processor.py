"""OpenCV-first image preprocessing and edge/corner extraction for stockpile views.

By default (``enable_dl=False``), :class:`ImageProcessor` uses lightweight,
deterministic OpenCV routines (CLAHE contrast enhancement, adaptive
thresholding, Canny edge detection, and corner tracking) with zero dependency
on PyTorch or TorchVision. This keeps serverless/container deployments (such as
AWS Lambda) lean and fast at import and startup time.

Optional deep-learning edge refinement (``enable_dl=True``) lazily imports
``torch`` inside :meth:`initialize_dl_model` and :meth:`detect_pile_edges` so
environments without ``torch`` installed never fail on module import.
"""

import logging
import os
from pathlib import Path

import cv2
import numpy as np


class ImageProcessor:
    """Preprocess top and front stockpile images and extract edges, masks, and corners."""

    def __init__(self, enable_dl=False):
        """Initialize the image processor.

        Args:
            enable_dl: When ``True``, attempt to load an optional DeepLabV3
                segmentation model via :meth:`initialize_dl_model`. Defaults to
                ``False`` so no PyTorch import or network hub lookup runs unless
                explicitly requested.
        """
        logging.getLogger(__name__).setLevel(logging.INFO)
        # Keep device as a plain string until PyTorch is explicitly loaded.
        self.device = "cpu"
        self.edge_model = None
        self.use_dl = False  # Default to traditional OpenCV methods
        if enable_dl:
            self.initialize_dl_model()

    def initialize_dl_model(self):
        """Lazily import PyTorch and load the optional DeepLabV3 edge model.

        Falls back gracefully to OpenCV processing if ``torch`` is not
        installed or model weights cannot be loaded.
        """
        try:
            # Lazy import ensures torch is never required when enable_dl=False.
            import torch

            logging.info("Initializing deep learning model...")
            self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

            # Try offline model first before attempting a hub download.
            model_path = Path(__file__).parent / "models" / "deeplabv3_resnet50.pth"
            if model_path.exists():
                self.edge_model = torch.load(model_path, map_location=self.device)
            else:
                self.edge_model = torch.hub.load(
                    "pytorch/vision:v0.10.0",
                    "deeplabv3_resnet50",
                    pretrained=True,
                    force_reload=False,
                    trust_repo=True,
                )
                os.makedirs(model_path.parent, exist_ok=True)
                torch.save(self.edge_model, model_path)

            self.edge_model.to(self.device)
            self.edge_model.eval()
            self.use_dl = True
            logging.info("Deep learning model initialized successfully")
        except Exception as e:
            self.use_dl = False
            self.edge_model = None
            logging.warning(f"Deep learning model initialization failed: {str(e)}")
            logging.info("Falling back to traditional methods")

    @staticmethod
    def preprocess_image(image):
        """Convert BGR image to grayscale and smooth high-frequency noise."""
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        blurred = cv2.GaussianBlur(gray, (5, 5), 0)
        return blurred

    @staticmethod
    def detect_edges(image):
        """Detect structural edges using standard Canny thresholds."""
        edges = cv2.Canny(image, 50, 150)
        return edges

    @staticmethod
    def detect_corners(image, max_corners=4):
        """Track dominant Shi-Tomasi corners on a grayscale or masked image."""
        corners = cv2.goodFeaturesToTrack(
            image,
            maxCorners=max_corners,
            qualityLevel=0.01,
            minDistance=100,
        )
        if corners is not None:
            corners = np.float32(corners)
            corners = corners.reshape(-1, 2)
        return corners

    @staticmethod
    def sort_corners(corners):
        """Order 2D corners counter-clockwise around their centroid."""
        center = np.mean(corners, axis=0)
        angles = np.arctan2(corners[:, 1] - center[1], corners[:, 0] - center[0])
        return corners[np.argsort(angles)]

    @staticmethod
    def enhance_edges(image):
        """Enhance local contrast with CLAHE for sharper edge and corner detection."""
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        enhanced = clahe.apply(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY))
        return enhanced

    @staticmethod
    def get_cube_mask(image):
        """Extract foreground mask using adaptive Gaussian thresholding."""
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        blur = cv2.GaussianBlur(gray, (5, 5), 0)
        thresh = cv2.adaptiveThreshold(
            blur,
            255,
            cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
            cv2.THRESH_BINARY,
            11,
            2,
        )
        return thresh

    def detect_pile_edges(self, image):
        """Extract closed pile edges via OpenCV Canny (or optional DL fusion if enabled)."""
        enhanced = self.enhance_edges(image)

        if self.use_dl and self.edge_model is not None:
            # Lazy import keeps torch optional unless enable_dl=True succeeded.
            import torch
            import torch.nn.functional as F

            input_tensor = torch.from_numpy(enhanced).float()
            input_tensor = input_tensor.unsqueeze(0).unsqueeze(0)
            input_tensor = F.interpolate(input_tensor, size=(224, 224))
            input_tensor = input_tensor.to(self.device)

            with torch.no_grad():
                output = self.edge_model(input_tensor)["out"][0]
                edges_dl = F.interpolate(
                    output.unsqueeze(0),
                    size=image.shape[:2],
                    mode="bilinear",
                ).squeeze(0)
                edges_dl = edges_dl.argmax(0).cpu().numpy()

            edges_cv = cv2.Canny(enhanced, 50, 150)
            edges = cv2.bitwise_and(edges_dl.astype(np.uint8), edges_cv)
        else:
            edges = cv2.Canny(enhanced, 50, 150)

        return self.post_process_edges(edges)

    def post_process_edges(self, edges):
        """Apply morphological closing to bridge minor gaps in detected edges."""
        kernel = np.ones((3, 3), np.uint8)
        edges = cv2.morphologyEx(edges, cv2.MORPH_CLOSE, kernel)
        return edges

    def detect_edge_points_pair(self, top_image, front_image):
        """Extract external contour coordinates and edge maps for a top/front pair."""
        top_edges = self.detect_pile_edges(top_image)
        front_edges = self.detect_pile_edges(front_image)

        top_contours, _ = cv2.findContours(top_edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        front_contours, _ = cv2.findContours(front_edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        top_points = (
            np.vstack([cont.reshape(-1, 2) for cont in top_contours])
            if top_contours
            else np.empty((0, 2), dtype=np.int32)
        )
        front_points = (
            np.vstack([cont.reshape(-1, 2) for cont in front_contours])
            if front_contours
            else np.empty((0, 2), dtype=np.int32)
        )

        return {
            "top_points": top_points,
            "front_points": front_points,
            "top_edges": top_edges,
            "front_edges": front_edges,
        }

    def process_image_pair(self, top_image, front_image):
        """Process both views and return enhanced images, binary masks, and corners."""
        top_enhanced = self.enhance_edges(top_image)
        front_enhanced = self.enhance_edges(front_image)

        top_mask = self.get_cube_mask(top_image)
        front_mask = self.get_cube_mask(front_image)

        top_corners = self.detect_corners(top_enhanced * (top_mask // 255))
        front_corners = self.detect_corners(front_enhanced * (front_mask // 255))

        return {
            "top_corners": top_corners,
            "front_corners": front_corners,
            "top_enhanced": top_enhanced,
            "front_enhanced": front_enhanced,
            "top_mask": top_mask,
            "front_mask": front_mask,
        }
