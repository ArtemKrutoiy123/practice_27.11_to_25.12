import bmesh
import bpy

def mesh_values(items, attribute, width):
    values = [0] * (len(items) * width)
    items.foreach_get(attribute, values)
    return values

def mesh_topology(mesh):
    return (len(mesh.vertices), mesh_values(mesh.edges, "vertices", 2),
            mesh_values(mesh.loops, "vertex_index", 1), mesh_values(mesh.polygons, "loop_total", 1))

def mesh_snapshot(mesh, matrix):
    return [list(row) for row in matrix], mesh_values(mesh.vertices, "co", 3), mesh_topology(mesh)

def object_snapshot(obj, depsgraph):
    evaluated = obj.evaluated_get(depsgraph)
    if obj.mode != "EDIT":
        return mesh_snapshot(evaluated.data, evaluated.matrix_world)
    mesh = evaluated.to_mesh()
    try:
        return mesh_snapshot(mesh, evaluated.matrix_world)
    finally:
        evaluated.to_mesh_clear()

def geometry_elements(bm, mm):
    """Индексы проблемных элементов одной сетки, без изменения её топологии."""
    bm.verts.index_update()
    bm.edges.index_update()
    bm.faces.index_update()
    return {
        "BOUNDARY": [e.index for e in bm.edges if e.is_boundary],
        "NON_MANIFOLD": [e.index for e in bm.edges if not e.is_manifold and not e.is_boundary],
        "LOOSE": [v.index for v in bm.verts if not v.link_edges],
        "TINY": [f.index for f in bm.faces if f.calc_area() * mm * mm <= 0.00000001],
        "NORMALS": [e.index for e in bm.edges if e.is_manifold and not e.is_contiguous],
    }

def connected_parts(bm):
    bm.verts.index_update()
    seen = set()
    groups = []
    for start in bm.verts:
        if start.index in seen:
            continue
        seen.add(start.index)
        pending = [start]
        group = []
        while pending:
            vertex = pending.pop()
            group.append(vertex.index)
            for edge in vertex.link_edges:
                neighbor = edge.other_vert(vertex)
                if neighbor.index not in seen:
                    seen.add(neighbor.index)
                    pending.append(neighbor)
        groups.append(group)
    return groups

def measure(points):
    low, high = [float("inf")] * 3, [float("-inf")] * 3
    for point in points:
        for axis in range(3):
            low[axis] = min(low[axis], point[axis])
            high[axis] = max(high[axis], point[axis])
    return [high[axis] - low[axis] for axis in range(3)]

def describe_parts(bm, groups, mm):
    """Размеры и число элементов; небольшие фрагменты первыми, без удаления."""
    bm.verts.ensure_lookup_table()
    owners = [0] * len(bm.verts)
    parts = []
    for number, indices in enumerate(groups):
        for index in indices:
            owners[index] = number
        size = measure(bm.verts[index].co for index in indices)
        parts.append({"seed": min(indices), "vertex_count": len(indices), "face_count": 0,
                      "dimensions": [value * mm for value in size]})
    for face in bm.faces:
        parts[owners[face.verts[0].index]]["face_count"] += 1
    return sorted(parts, key=lambda part: (max(part["dimensions"]), part["vertex_count"], part["seed"]))

def copy_mesh(mesh):
    bm = bmesh.new()
    bm.from_mesh(mesh)
    return bm

def analyze_object(obj, scene, settings, depsgraph=None):
    """Размеры, проблемы и данные вычисленной сетки одной детали."""
    depsgraph = depsgraph or bpy.context.evaluated_depsgraph_get()
    evaluated = obj.evaluated_get(depsgraph)
    mesh = evaluated.data
    issues = []

    def issue(kind, title, detail, count=0):
        issues.append({"kind": kind, "title": title, "detail": detail, "count": count})

    snapshot = mesh_snapshot(mesh, evaluated.matrix_world)
    if not mesh.vertices:
        issue("EMPTY", "В детали нет вершин", "Выберите объект с геометрией.")
        return {"dimensions": (0, 0, 0), "issues": issues, "snapshot": snapshot,
                "parts": [], "part_count": 0, "parts_selectable": False}
    mm = scene.unit_settings.scale_length * 1000
    matrix = evaluated.matrix_world
    dimensions = tuple(measure(matrix @ vertex.co * mm for vertex in mesh.vertices))
    for axis, actual, allowed in zip("XYZ", dimensions, (settings.size_x, settings.size_y, settings.size_z)):
        if actual > allowed + 0.0001:
            issue("SIZE", f"Не помещается по оси {axis}",
                  f"{actual:.2f} мм при области принтера {allowed:g} мм. "
                  f"Превышение: {actual - allowed:.2f} мм. Измените ориентацию или размер детали.")
        if settings.use_project_limit and actual > settings.project_limit + 0.0001:
            issue("LIMIT", f"Превышен предел проекта по {axis}",
                  f"{actual:.2f} мм при пределе проекта {settings.project_limit:g} мм.")
    bm = copy_mesh(mesh)
    try:
        bm.transform(evaluated.matrix_world)
        elements = geometry_elements(bm, mm)
        if not bm.faces:
            issue("NO_FACES", "В объекте нет граней", "Для объёмной детали нужна поверхность.")
        descriptions = {
            "BOUNDARY": ("Открытые края", "У поверхности есть незамкнутые края. Проверьте отверстия и соединения."),
            "NON_MANIFOLD": ("Некорректные соединения", "Есть отдельные рёбра или рёбра, соединяющие больше двух граней."),
            "LOOSE": ("Отдельные вершины", "Эти точки не соединены с поверхностью детали."),
            "TINY": ("Очень малые грани", "Есть грани почти нулевой площади. Причиной могут быть близкие вершины."),
            "NORMALS": ("Направление граней", "Соседние грани направлены несогласованно. Пересчёт может исправить их направление."),
        }
        for kind, indices in elements.items():
            if indices:
                title, detail = descriptions[kind]
                issue(kind, title, detail, len(indices))
        groups = connected_parts(bm)
        # Одна связная деталь не требует описания отдельных фрагментов.
        parts = describe_parts(bm, groups, mm)[:100] if len(groups) > 1 else []
        same_topology = not parts or snapshot[2] == mesh_topology(obj.data)
        return {"dimensions": dimensions, "issues": issues, "snapshot": snapshot,
                "parts": parts, "part_count": len(groups), "parts_selectable": same_topology}
    finally:
        bm.free()

def check_mesh(obj, scene, settings):
    """Короткий программный интерфейс проверки, также используется тестами."""
    result = analyze_object(obj, scene, settings)
    messages = [f"{i['title']}: {i['count']}. {i['detail']}" if i['count'] else f"{i['title']}. {i['detail']}"
                for i in result["issues"]]
    return (result["dimensions"], "ERROR" if messages else "OK",
            "\n".join(messages) or "Базовые проверки пройдены.")
