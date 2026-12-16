import numpy as np
import matplotlib.pyplot as plt
from mpl_toolkits.mplot3d import Axes3D
from scipy.spatial import ConvexHull

class CubeVisualizer:
    def __init__(self):
        self.fig = plt.figure(figsize=(10, 8))
        self.ax = self.fig.add_subplot(111, projection='3d')
        
    def plot_cube(self, corners_3d, volume):
        self.ax.clear()
        corners = np.array(corners_3d)
        
        # Plot vertices
        self.ax.scatter(corners[:, 0], corners[:, 1], corners[:, 2], c='r', marker='o')
        
        # Create convex hull for visualization
        hull = ConvexHull(corners)
        
        # Plot edges of the hull
        for simplex in hull.simplices:
            pts = corners[simplex]
            # Plot the triangle faces
            self.ax.plot_trisurf(pts[:,0], pts[:,1], pts[:,2], color='b', alpha=0.3)
            # Plot the edges
            self.ax.plot(pts[[0,1], 0], pts[[0,1], 1], pts[[0,1], 2], 'k-')
            self.ax.plot(pts[[1,2], 0], pts[[1,2], 1], pts[[1,2], 2], 'k-')
            self.ax.plot(pts[[2,0], 0], pts[[2,0], 1], pts[[2,0], 2], 'k-')
            
        # Add volume text
        center = np.mean(corners, axis=0)
        self.ax.text(
            center[0], center[1], np.max(corners[:, 2]),
            f'Volume: {volume:.2f} m³',
            horizontalalignment='center'
        )
        
        # Set labels and title
        self.ax.set_xlabel('X (meters)')
        self.ax.set_ylabel('Y (meters)')
        self.ax.set_zlabel('Z (meters)')
        self.ax.set_title('3D Pile Reconstruction')
        
        # Set equal aspect ratio
        max_range = np.array([
            corners[:,0].max()-corners[:,0].min(),
            corners[:,1].max()-corners[:,1].min(),
            corners[:,2].max()-corners[:,2].min()
        ]).max() / 2.0
        
        mid_x = (corners[:,0].max()+corners[:,0].min()) * 0.5
        mid_y = (corners[:,1].max()+corners[:,1].min()) * 0.5
        mid_z = (corners[:,2].max()+corners[:,2].min()) * 0.5
        
        self.ax.set_xlim(mid_x - max_range, mid_x + max_range)
        self.ax.set_ylim(mid_y - max_range, mid_y + max_range)
        self.ax.set_zlim(mid_z - max_range, mid_z + max_range)
        
    def show(self):
        plt.show()

