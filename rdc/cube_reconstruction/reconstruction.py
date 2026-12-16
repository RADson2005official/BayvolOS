import numpy as np

class CubeReconstructor:
    def __init__(self, top_camera_matrix, front_camera_matrix):
        self.top_matrix_inv = np.linalg.inv(top_camera_matrix)
        self.front_matrix_inv = np.linalg.inv(front_camera_matrix)

    def pixel_to_world(self, pixel_coords, camera_matrix_inv):
        homogeneous = np.append(pixel_coords, 1)
        world_coords = camera_matrix_inv.dot(homogeneous)
        return world_coords[:2]

    def reconstruct_corner(self, top_pixel, front_pixel):
        xy = self.pixel_to_world(top_pixel, self.top_matrix_inv)
        xz = self.pixel_to_world(front_pixel, self.front_matrix_inv)
        return np.array([xy[0], xy[1], xz[1]])

    def calculate_volume(self, corners_3d):
        if len(corners_3d) < 4:
            raise ValueError(f"Expected at least 4 corners, got {len(corners_3d)}")

        if len(corners_3d) >= 8:
            # First 4 points form base, next 4 form top
            edges = [
                np.linalg.norm(corners_3d[i] - corners_3d[(i + 1) % 4])
                for i in range(4)
            ]
            height = np.linalg.norm(corners_3d[0] - corners_3d[4])
            base_edge = np.mean(edges)
            return float(base_edge * base_edge * height)

        # 4-corner fallback: derive base area from (x, y) and height from z span
        pts = np.asarray(corners_3d, dtype=float)
        edges_xy = [np.linalg.norm(pts[i, :2] - pts[(i + 1) % 4, :2]) for i in range(4)]
        base_edge = float(np.mean(edges_xy))
        height = float(np.max(pts[:, 2]) - np.min(pts[:, 2]))
        return float(base_edge * base_edge * height)
