import cv2
import numpy as np
import time
import logging
import os

logging.basicConfig(level=logging.DEBUG)
logger = logging.getLogger(__name__)

class CameraCalibration:
    def __init__(self):
        self.mtx = None
        self.dist = None
        
    def calibrate_camera(self, checkerboard_images, board_size=(9,6)):
        criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 30, 0.001)
        objp = np.zeros((board_size[0] * board_size[1], 3), np.float32)
        objp[:,:2] = np.mgrid[0:board_size[0],0:board_size[1]].T.reshape(-1,2)
        objpoints, imgpoints = [], []

        for img in checkerboard_images:
            gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
            ret, corners = cv2.findChessboardCorners(gray, board_size, None)
            if ret:
                corners2 = cv2.cornerSubPix(gray, corners, (11,11), (-1,-1), criteria)
                objpoints.append(objp)
                imgpoints.append(corners2)

        ret, self.mtx, self.dist, rvecs, tvecs = cv2.calibrateCamera(
            objpoints, imgpoints, gray.shape[::-1], None, None)
        return self.mtx, self.dist

class DualCameraSystem:
    def __init__(self, top_camera_index=0, front_camera_index=1, max_retries=3):
        self.top_camera = None
        self.front_camera = None
        self.debug_mode = True
        self.image_fallback = False
        self.initialize_cameras(top_camera_index, front_camera_index, max_retries)

    def detect_available_cameras(self, max_ports=10):
        available_cameras = []
        logger.debug("Scanning for available cameras...")
        
        for i in range(max_ports):
            try:
                logger.debug(f"Trying camera index {i}")
                cap = cv2.VideoCapture(i, cv2.CAP_ANY)
                
                if cap.isOpened():
                    # Test reading a frame
                    ret, frame = cap.read()
                    if ret and frame is not None:
                        # Get camera info
                        width = cap.get(cv2.CAP_PROP_FRAME_WIDTH)
                        height = cap.get(cv2.CAP_PROP_FRAME_HEIGHT)
                        fps = cap.get(cv2.CAP_PROP_FPS)
                        
                        logger.debug(f"Camera {i} detected: {width}x{height} @ {fps}fps")
                        available_cameras.append(i)
                    else:
                        logger.debug(f"Camera {i} opened but failed to read frame")
                        
                cap.release()
            except Exception as e:
                logger.debug(f"Error testing camera {i}: {str(e)}")
                
        logger.info(f"Found {len(available_cameras)} available cameras: {available_cameras}")
        return available_cameras

    def initialize_cameras(self, top_index, front_index, max_retries):
        try:
            available_cameras = self.detect_available_cameras()
            
            if not available_cameras:
                logger.warning("No cameras detected, falling back to image files")
                self.image_fallback = True
                return self._initialize_image_fallback()

            if top_index not in available_cameras or front_index not in available_cameras:
                if len(available_cameras) >= 2:
                    logger.warning(f"Requested cameras {top_index}, {front_index} not available")
                    logger.warning(f"Using available cameras: {available_cameras[0]}, {available_cameras[1]}")
                    top_index, front_index = available_cameras[0], available_cameras[1]
                else:
                    raise RuntimeError(f"Need 2 cameras, only found: {len(available_cameras)}")

            for attempt in range(max_retries):
                logger.debug(f"Camera initialization attempt {attempt + 1}/{max_retries}")
                
                try:
                    self.top_camera = self._init_single_camera(top_index, "top")
                    self.front_camera = self._init_single_camera(front_index, "front")
                    
                    if self.top_camera and self.front_camera:
                        self._warm_up_cameras()
                        return
                except Exception as e:
                    logger.error(f"Camera initialization error: {str(e)}")
                    self.release_cameras()
                    time.sleep(1)
            
            raise RuntimeError("Failed to initialize cameras after multiple attempts")
            
        except Exception as e:
            logger.error(f"Camera initialization failed: {str(e)}")
            self.image_fallback = True
            self._initialize_image_fallback()

    def _init_single_camera(self, index, name):
        logger.debug(f"Initializing {name} camera at index {index}")
        cap = cv2.VideoCapture(index, cv2.CAP_ANY)
        
        if not cap.isOpened():
            raise RuntimeError(f"Failed to open {name} camera at index {index}")
            
        # Set camera properties
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
        cap.set(cv2.CAP_PROP_AUTOFOCUS, 0)  # Disable autofocus
        
        return cap

    def _warm_up_cameras(self):
        logger.debug("Warming up cameras...")
        for _ in range(5):
            self.top_camera.read()
            self.front_camera.read()
            time.sleep(0.1)

    def _initialize_image_fallback(self):
        logger.info("Initializing image fallback mode")
        # Load sample images if available
        sample_dir = os.path.join(os.path.dirname(__file__), 'sample_images')
        if os.path.exists(sample_dir):
            self.top_image = cv2.imread(os.path.join(sample_dir, 'top_view.jpg'))
            self.front_image = cv2.imread(os.path.join(sample_dir, 'front_view.jpg'))
            if self.top_image is not None and self.front_image is not None:
                return True
        logger.error("Failed to load sample images")
        return False

    def get_synchronized_frames(self):
        if self.image_fallback:
            return self.top_image, self.front_image
            
        if not (self.top_camera and self.front_camera):
            logger.error("Cameras not initialized")
            return None, None
            
        ret1, top_frame = self.top_camera.read()
        ret2, front_frame = self.front_camera.read()
        
        if not (ret1 and ret2):
            logger.warning("Failed to capture frames")
            return None, None
            
        return top_frame, front_frame

    def release_cameras(self):
        if self.top_camera:
            self.top_camera.release()
        if self.front_camera:
            self.front_camera.release()

    def __del__(self):
        self.release_cameras()
