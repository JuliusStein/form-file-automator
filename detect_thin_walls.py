import argparse
import os
import pathlib
import sys
import csv
import openstl
import numpy as np

def triangle_area(v1, v2, v3):
        a = np.linalg.norm(v2 - v1)
        b = np.linalg.norm(v3 - v2)
        c = np.linalg.norm(v1 - v3)
        s = (a + b + c) / 2
        return np.sqrt(s * (s - a) * (s - b) * (s - c))

def join_faces(vertices, faces, normal_threshold=0.01):
    """Group coplanar faces together by normal similarity and proximity"""
    face_normals = []
    face_centers = []
    for face in faces:
        v1, v2, v3 = vertices[face]
        normal = find_face_normal(v1, v2, v3)
        face_normals.append(normal)
        face_centers.append((v1 + v2 + v3) / 3)
    
    # Start by grouping faces with very similar normals
    groups = []
    used = set()
    
    for i in range(len(faces)):
        if i in used:
            continue
        
        group = [i]
        used.add(i)
        
        # Find all faces with similar normals to face i
        for j in range(i + 1, len(faces)):
            if j in used:
                continue
            
            # Check if normals are similar (high dot product)
            if np.dot(face_normals[i], face_normals[j]) > (1 - normal_threshold):
                group.append(j)
                used.add(j)
        
        groups.append(group)
    
    return groups

def find_largest_group(vertices, faces, groups):
    largest_area = 0
    largest_group = None
    for group in groups:
        group_area = 0
        for face_index in group:
            v1, v2, v3 = vertices[faces[face_index]]
            group_area += triangle_area(v1, v2, v3)
        if group_area > largest_area:
            largest_area = group_area
            largest_group = group
    print(f"Largest group area: {largest_area}")
    return largest_group

def find_face_normal(v1, v2, v3):
    edge1 = v2 - v1
    edge2 = v3 - v1
    normal = np.cross(edge1, edge2)
    return normal / np.linalg.norm(normal)

def find_thin_walls(vertices, faces, groups, distance_threshold=0.1):
    """Find groups of faces that form thin walls"""
    thin_walls = []
    for group in groups:
        group_faces = [faces[i] for i in group]
        group_vertices = [vertices[i] for i in group_faces]
        group_normals = [find_face_normal(*vertices[face]) for face in group_faces]
        # Check if all normals are similar
        if all(np.dot(group_normals[0], normal) > 0.99 for normal in group_normals):
            # Calculate centroids of faces
            centroids = [np.mean(vertices[face], axis=0) for face in group_faces]
            # Calculate distances between centroids along the normal direction
            normal_direction = group_normals[0]
            distances = []
            for i in range(len(centroids)):
                for j in range(i + 1, len(centroids)):
                    distance = np.abs(np.dot(centroids[i] - centroids[j], normal_direction))
                    distances.append(distance)
            # Check if any distance is less than the threshold
            if any(distance < distance_threshold for distance in distances):
                thin_walls.append(group)
    return thin_walls


parser = argparse.ArgumentParser(description="Process a folder of STL files and detect thin walls.")
parser.add_argument("folder", type=str, help="Path to the folder containing STL files")
args = parser.parse_args()

folder_path = os.path.abspath(args.folder)

if not os.path.isdir(folder_path):
    print(f"Error: {folder_path} is not a directory")
    sys.exit(1)

# Find all .stl files in the folder
stl_files = []
for file in os.listdir(folder_path):
    if file.endswith('.stl'):
        stl_files.append(os.path.join(folder_path, file))

if not stl_files:
    print(f"No .stl files found in {folder_path}")
    sys.exit(1)

# Process each file and collect results
results = []

for file_path in sorted(stl_files):
    model_name = os.path.splitext(os.path.basename(file_path))[0]
    print(f"Processing {model_name}...", end=" ")
    
    try:
        deserialized_quad = openstl.read(file_path)
        vertices, faces = openstl.convert.verticesandfaces(deserialized_quad)
        groups = join_faces(vertices, faces)
        
        thin_walls = find_thin_walls(vertices, faces, groups)
        severity_score = len(thin_walls) / len(groups) if groups else 0
        
        results.append({
            'model_name': model_name,
            'thin_walls': len(thin_walls),
            'severity_score': severity_score
        })
        print(f"Found {len(thin_walls)} thin walls (severity: {severity_score:.4f})")
    except Exception as e:
        print(f"Error: {e}")
        results.append({
            'model_name': model_name,
            'thin_walls': -1,
            'severity_score': -1
        })

# Write results to CSV
csv_output_path = os.path.join(folder_path, 'thin_walls_report.csv')
with open(csv_output_path, 'w', newline='') as csvfile:
    fieldnames = ['model_name', 'thin_walls', 'severity_score']
    writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
    
    writer.writeheader()
    for row in results:
        writer.writerow(row)

print(f"\nResults written to {csv_output_path}")