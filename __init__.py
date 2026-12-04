bl_info = {
	"name": "Legacy GPU Selection Fix",
	"author": "RislaeD",
	"version": (1, 0, 0),
	"blender": (4, 2, 0),
	"location": "3D Viewport",
	"description": "Safe hybrid raycast & proximity selection bypassing broken GPU selection buffers on legacy hardware",
	"category": "3D View",
}

import bpy
from bpy.app.handlers import persistent
from bpy_extras import view3d_utils
from mathutils import Vector

def get_preferences(context=None):
	if context is None:
		context = bpy.context
	try:
		addons = context.preferences.addons
		for name in (__package__, __name__, "legacy_gpu_fix"):
			if name and name in addons:
				return addons[name].preferences
	except Exception:
		pass
	return None

class LegacyGPUFixPreferences(bpy.types.AddonPreferences):
	bl_idname = __package__ if __package__ else __name__

	fix_selection: bpy.props.BoolProperty(
		name="Safe CPU Selection",
		description="Replace native GPU-based selection buffer with safe CPU raycasting and proximity picking",
		default=True,
		update=lambda self, context: update_preferences(self, context),
	)
	fix_outline: bpy.props.BoolProperty(
		name="Disable Outline Selection",
		description="Disable viewport selection outline overlay to prevent GPU shader crashes",
		default=True,
		update=lambda self, context: update_preferences(self, context),
	)
	fix_material_preview: bpy.props.BoolProperty(
		name="Block Material Preview",
		description="Prevent switching to Material Preview (EEVEE Next) mode which crashes on legacy GPUs",
		default=True,
		update=lambda self, context: update_preferences(self, context),
	)
	fix_rendered_overlays: bpy.props.BoolProperty(
		name="Disable Overlays in Rendered Mode",
		description="Lock and turn off viewport overlays in Rendered mode to prevent GPU shader crashes, restoring state on return to other modes",
		default=True,
		update=lambda self, context: update_preferences(self, context),
	)

	def draw(self, context):
		layout = self.layout
		col = layout.column(align=True)
		col.prop(self, "fix_selection")
		col.prop(self, "fix_outline")
		col.prop(self, "fix_material_preview")
		col.prop(self, "fix_rendered_overlays")

def update_preferences(self, context):
	apply_keymap_changes()
	if not self.fix_rendered_overlays:
		wm = bpy.context.window_manager
		if wm:
			for window in wm.windows:
				if window.screen:
					for area in window.screen.areas:
						if area.type == "VIEW_3D":
							for space in area.spaces:
								if space.type == "VIEW_3D":
									ptr = space.as_pointer()
									if ptr in saved_overlay_states:
										was_active = saved_overlay_states.pop(ptr)
										if was_active:
											space.overlay.show_overlays = True
	enforce_safe_settings()
	wm = bpy.context.window_manager
	if wm:
		for window in wm.windows:
			if window.screen:
				for area in window.screen.areas:
					if area.type == "VIEW_3D":
						area.tag_redraw()

saved_overlay_states = {}

def enforce_safe_settings():
	prefs = get_preferences()
	fix_outline = True if (prefs is None or prefs.fix_outline) else False
	fix_material = True if (prefs is None or prefs.fix_material_preview) else False
	fix_rendered_overlays = True if (prefs is None or prefs.fix_rendered_overlays) else False

	if fix_outline:
		try:
			if hasattr(bpy.context.preferences.view, "use_select_outline"):
				bpy.context.preferences.view.use_select_outline = False
		except Exception:
			pass
	try:
		wm = bpy.context.window_manager
		if wm:
			active_ptrs = set()
			for window in wm.windows:
				if window.screen:
					for area in window.screen.areas:
						if area.type == "VIEW_3D":
							for space in area.spaces:
								if space.type == "VIEW_3D":
									space_ptr = space.as_pointer()
									active_ptrs.add(space_ptr)
									if fix_outline:
										if hasattr(space, "overlay") and space.overlay.show_outline_selected:
											space.overlay.show_outline_selected = False
											space.overlay.show_wireframes = True
									if fix_material and space.shading.type == "MATERIAL":
										space.shading.type = "RENDERED"
									if fix_rendered_overlays:
										if space.shading.type == "RENDERED":
											if space_ptr not in saved_overlay_states:
												saved_overlay_states[space_ptr] = space.overlay.show_overlays
											if space.overlay.show_overlays:
												space.overlay.show_overlays = False
										else:
											if space_ptr in saved_overlay_states:
												was_active = saved_overlay_states.pop(space_ptr)
												if was_active:
													space.overlay.show_overlays = True
									else:
										if space_ptr in saved_overlay_states:
											was_active = saved_overlay_states.pop(space_ptr)
											if was_active:
												space.overlay.show_overlays = True
			dead_ptrs = [p for p in saved_overlay_states if p not in active_ptrs]
			for p in dead_ptrs:
				del saved_overlay_states[p]
	except Exception:
		pass

modified_kmis = []
disabled_kmis = []

def apply_keymap_changes():
	prefs = get_preferences()
	fix_sel = True if (prefs is None or prefs.fix_selection) else False
	fix_overlays = True if (prefs is None or prefs.fix_rendered_overlays) else False

	wm = bpy.context.window_manager
	if not wm or not wm.keyconfigs:
		return
	kc = wm.keyconfigs.user
	if not kc:
		return

	# Clean up any previous addon keyconfig entries
	kc_addon = wm.keyconfigs.addon
	if kc_addon:
		for km in kc_addon.keymaps:
			for kmi in list(km.keymap_items):
				if kmi.idname in {"view3d.legacy_select", "view3d.legacy_toggle_overlays"}:
					try:
						km.keymap_items.remove(kmi)
					except Exception:
						pass

	for km in kc.keymaps:
		for kmi in km.keymap_items:
			if fix_sel:
				# Replace view3d.select directly in user keymaps
				if kmi.idname == "view3d.select":
					kmi.idname = "view3d.legacy_select"
					kmi.active = True
					try:
						if kmi.shift:
							kmi.properties.extend = True
							kmi.properties.toggle = True
						if kmi.ctrl:
							kmi.properties.deselect = True
					except Exception:
						pass
					if (kmi, "view3d.select") not in modified_kmis:
						modified_kmis.append((kmi, "view3d.select"))
				elif kmi.idname == "view3d.legacy_select":
					kmi.active = True
					if (kmi, "view3d.select") not in modified_kmis:
						modified_kmis.append((kmi, "view3d.select"))
				# Disable box select operators that crash on GPU selection buffer
				elif kmi.idname in {"view3d.select_box", "view3d.box_select"}:
					if kmi.active:
						kmi.active = False
						if kmi not in disabled_kmis:
							disabled_kmis.append(kmi)
			else:
				if kmi.idname == "view3d.legacy_select":
					kmi.idname = "view3d.select"
				elif kmi.idname in {"view3d.select_box", "view3d.box_select"}:
					kmi.active = True

			if fix_overlays:
				if kmi.idname == "wm.context_toggle":
					try:
						if getattr(kmi.properties, "data_path", "") == "space_data.overlay.show_overlays":
							kmi.idname = "view3d.legacy_toggle_overlays"
							if (kmi, "wm.context_toggle") not in modified_kmis:
								modified_kmis.append((kmi, "wm.context_toggle"))
					except Exception:
						pass
				elif kmi.idname == "view3d.legacy_toggle_overlays":
					if (kmi, "wm.context_toggle") not in modified_kmis:
						modified_kmis.append((kmi, "wm.context_toggle"))
			else:
				if kmi.idname == "view3d.legacy_toggle_overlays":
					kmi.idname = "wm.context_toggle"
					try:
						kmi.properties.data_path = "space_data.overlay.show_overlays"
					except Exception:
						pass

def revert_keymap_changes():
	for kmi, orig_idname in modified_kmis:
		try:
			kmi.idname = orig_idname
			if orig_idname == "wm.context_toggle":
				kmi.properties.data_path = "space_data.overlay.show_overlays"
		except Exception:
			pass
	modified_kmis.clear()

	for kmi in disabled_kmis:
		try:
			kmi.active = True
		except Exception:
			pass
	disabled_kmis.clear()

orig_header_draw = None
orig_shading_pie_draw = None
orig_shading_ex_pie_draw = None
orig_overlay_object_draw = None
msgbus_owner = object()

def on_shading_type_change():
	try:
		enforce_safe_settings()
	except Exception:
		pass

class LayoutProxy:
	def __init__(self, real_layout, is_rendered, fix_overlays):
		super().__setattr__("_real", real_layout)
		super().__setattr__("_is_rendered", is_rendered)
		super().__setattr__("_fix_overlays", fix_overlays)

	def prop(self, data, property, *args, **kwargs):
		if property == "show_overlays" and self._is_rendered and self._fix_overlays:
			self._real.enabled = False
		return self._real.prop(data, property, *args, **kwargs)

	def __getattr__(self, name):
		attr = getattr(self._real, name)
		if callable(attr):
			def wrapper(*args, **kwargs):
				res = attr(*args, **kwargs)
				if isinstance(res, bpy.types.UILayout):
					return LayoutProxy(res, self._is_rendered, self._fix_overlays)
				return res
			return wrapper
		return attr

	def __setattr__(self, name, value):
		if name in {"_real", "_is_rendered", "_fix_overlays"}:
			super().__setattr__(name, value)
		else:
			setattr(self._real, name, value)

class HeaderProxy:
	def __init__(self, real_header, is_rendered, fix_overlays):
		self._real = real_header
		self.layout = LayoutProxy(real_header.layout, is_rendered, fix_overlays)

	def __getattr__(self, name):
		return getattr(self._real, name)

def custom_header_draw(self, context):
	prefs = get_preferences(context)
	fix_overlays = bool(prefs is None or prefs.fix_rendered_overlays)
	space = getattr(context, "space_data", None)
	is_rendered = bool(space and space.type == "VIEW_3D" and space.shading.type == "RENDERED")

	if fix_overlays and is_rendered:
		proxy = HeaderProxy(self, is_rendered=True, fix_overlays=True)
		orig_header_draw(proxy, context)
	else:
		orig_header_draw(self, context)

def custom_shading_pie_draw(self, context):
	pie = self.layout.menu_pie()
	view = context.space_data
	pie.prop_enum(view.shading, "type", value="WIREFRAME")
	pie.prop_enum(view.shading, "type", value="SOLID")
	prefs = get_preferences(context)
	if prefs and not prefs.fix_material_preview:
		pie.prop_enum(view.shading, "type", value="MATERIAL")
	else:
		sub = pie.row()
		sub.enabled = False
		sub.prop_enum(view.shading, "type", value="MATERIAL", text="Material (Unsupported)")
	pie.prop_enum(view.shading, "type", value="RENDERED")

def custom_shading_ex_pie_draw(self, context):
	pie = self.layout.menu_pie()
	view = context.space_data
	prefs = get_preferences(context)

	pie.prop_enum(view.shading, "type", value="WIREFRAME")
	pie.prop_enum(view.shading, "type", value="SOLID")

	try:
		from bl_ui.space_view3d import _toggle_xray_operator
		_toggle_xray_operator(pie, context)
	except Exception:
		pie.prop(view.shading, "show_xray", text="Toggle X-Ray")

	if prefs and prefs.fix_rendered_overlays and view.shading.type == "RENDERED":
		sub = pie.row()
		sub.enabled = False
		sub.prop(view.overlay, "show_overlays", text="Overlays (Unsupported)", icon="OVERLAY")
	else:
		pie.prop(view.overlay, "show_overlays", text="Toggle Overlays", icon="OVERLAY")

	if prefs and not prefs.fix_material_preview:
		pie.prop_enum(view.shading, "type", value="MATERIAL")
	else:
		sub = pie.row()
		sub.enabled = False
		sub.prop_enum(view.shading, "type", value="MATERIAL", text="Material (Unsupported)")

	pie.prop_enum(view.shading, "type", value="RENDERED")

def patch_ui():
	global orig_header_draw, orig_shading_pie_draw, orig_shading_ex_pie_draw, orig_overlay_object_draw
	try:
		import bl_ui.space_view3d
		if hasattr(bl_ui.space_view3d, "VIEW3D_PT_shading_options") and hasattr(bpy.types, "VIEW3D_PT_shading_options"):
			bpy.types.VIEW3D_PT_shading_options.draw = bl_ui.space_view3d.VIEW3D_PT_shading_options.draw
	except Exception:
		pass

	try:
		if hasattr(bpy.types, "VIEW3D_HT_header"):
			orig_header_draw = bpy.types.VIEW3D_HT_header.draw
			bpy.types.VIEW3D_HT_header.draw = custom_header_draw
	except Exception:
		pass

	try:
		if hasattr(bpy.types, "VIEW3D_MT_shading_pie"):
			orig_shading_pie_draw = bpy.types.VIEW3D_MT_shading_pie.draw
			bpy.types.VIEW3D_MT_shading_pie.draw = custom_shading_pie_draw
	except Exception:
		pass

	try:
		if hasattr(bpy.types, "VIEW3D_MT_shading_ex_pie"):
			orig_shading_ex_pie_draw = bpy.types.VIEW3D_MT_shading_ex_pie.draw
			bpy.types.VIEW3D_MT_shading_ex_pie.draw = custom_shading_ex_pie_draw
	except Exception:
		pass

	try:
		if hasattr(bpy.types, "VIEW3D_PT_overlay_object"):
			orig_overlay_object_draw = bpy.types.VIEW3D_PT_overlay_object.draw

			def custom_overlay_object_draw(self, context):
				layout = self.layout
				view = context.space_data
				overlay = view.overlay
				display_all = overlay.show_overlays
				mode = context.mode

				col = layout.column(align=True)
				col.active = display_all

				split = col.split()

				sub = split.column(align=True)
				sub.prop(overlay, "show_extras", text="Extras")
				subsub = sub.column()
				subsub.active = overlay.show_extras
				subsub.prop(overlay, "show_light_colors")
				sub.prop(overlay, "show_relationship_lines")

				prefs = get_preferences(context)
				if prefs and not prefs.fix_outline:
					sub.prop(overlay, "show_outline_selected")
				else:
					if overlay.show_outline_selected:
						overlay.show_outline_selected = False
					outline_box = sub.column()
					outline_box.enabled = False
					outline_box.prop(overlay, "show_outline_selected", text="Outline (Unsupported)")

				sub = split.column(align=True)
				sub.prop(overlay, "show_bones", text="Bones")
				sub.prop(overlay, "show_motion_paths")

				can_show_object_origins = mode not in {
					"PAINT_TEXTURE", "PAINT_2D", "SCULPT", "PAINT_VERTEX", "PAINT_WEIGHT",
					"SCULPT_CURVES", "PAINT_GREASE_PENCIL", "VERTEX_GREASE_PENCIL",
					"WEIGHT_GREASE_PENCIL", "SCULPT_GREASE_PENCIL",
				}
				subsub = sub.column()
				subsub.active = can_show_object_origins
				subsub.prop(overlay, "show_object_origins", text="Origins")
				subsub = sub.column()
				subsub.active = can_show_object_origins and overlay.show_object_origins
				subsub.prop(overlay, "show_object_origins_all", text="Origins (All)")

			bpy.types.VIEW3D_PT_overlay_object.draw = custom_overlay_object_draw
	except Exception:
		pass

	try:
		bpy.msgbus.subscribe_rna(
			key=(bpy.types.View3DShading, "type"),
			owner=msgbus_owner,
			args=(),
			notify=on_shading_type_change,
		)
		bpy.msgbus.subscribe_rna(
			key=(bpy.types.View3DOverlay, "show_outline_selected"),
			owner=msgbus_owner,
			args=(),
			notify=on_shading_type_change,
		)
		bpy.msgbus.subscribe_rna(
			key=(bpy.types.View3DOverlay, "show_overlays"),
			owner=msgbus_owner,
			args=(),
			notify=on_shading_type_change,
		)
	except Exception:
		pass

def unpatch_ui():
	global orig_header_draw, orig_shading_pie_draw, orig_shading_ex_pie_draw, orig_overlay_object_draw
	try:
		bpy.msgbus.clear_by_owner(msgbus_owner)
	except Exception:
		pass
	try:
		import bl_ui.space_view3d
		if hasattr(bl_ui.space_view3d, "VIEW3D_PT_shading_options") and hasattr(bpy.types, "VIEW3D_PT_shading_options"):
			bpy.types.VIEW3D_PT_shading_options.draw = bl_ui.space_view3d.VIEW3D_PT_shading_options.draw
	except Exception:
		pass
	if orig_header_draw and hasattr(bpy.types, "VIEW3D_HT_header"):
		bpy.types.VIEW3D_HT_header.draw = orig_header_draw
		orig_header_draw = None
	if orig_shading_pie_draw and hasattr(bpy.types, "VIEW3D_MT_shading_pie"):
		bpy.types.VIEW3D_MT_shading_pie.draw = orig_shading_pie_draw
		orig_shading_pie_draw = None
	if orig_shading_ex_pie_draw and hasattr(bpy.types, "VIEW3D_MT_shading_ex_pie"):
		bpy.types.VIEW3D_MT_shading_ex_pie.draw = orig_shading_ex_pie_draw
		orig_shading_ex_pie_draw = None
	if orig_overlay_object_draw and hasattr(bpy.types, "VIEW3D_PT_overlay_object"):
		bpy.types.VIEW3D_PT_overlay_object.draw = orig_overlay_object_draw
		orig_overlay_object_draw = None

@persistent
def on_load_post(dummy):
	saved_overlay_states.clear()
	enforce_safe_settings()
	apply_keymap_changes()

def dist_point_to_segment_2d(pt, p1, p2):
	v = p2 - p1
	len_sq = v.length_squared
	if len_sq < 1e-6:
		return (pt - p1).length
	t = max(0.0, min(1.0, (pt - p1).dot(v) / len_sq))
	proj = p1 + t * v
	return (pt - proj).length

class VIEW3D_OT_legacy_select(bpy.types.Operator):
	"""Select objects safely using CPU raycasting, bone segment testing, and proximity"""
	bl_idname = "view3d.legacy_select"
	bl_label = "Legacy Safe Select"
	bl_options = {"UNDO"}

	extend: bpy.props.BoolProperty(name="Extend", default=False)
	deselect: bpy.props.BoolProperty(name="Deselect", default=False)
	toggle: bpy.props.BoolProperty(name="Toggle", default=False)

	def invoke(self, context, event):
		prefs = get_preferences(context)
		if prefs and not prefs.fix_selection:
			try:
				return bpy.ops.view3d.select("INVOKE_DEFAULT", extend=self.extend, deselect=self.deselect, toggle=self.toggle)
			except Exception:
				return {"PASS_THROUGH"}

		if context.space_data is None or context.space_data.type != "VIEW_3D":
			return {"PASS_THROUGH"}

		# Pass through to native operators in non-object modes
		if context.mode != "OBJECT":
			try:
				return bpy.ops.view3d.select("INVOKE_DEFAULT", extend=self.extend, deselect=self.deselect, toggle=self.toggle)
			except Exception:
				return {"PASS_THROUGH"}

		region = context.region
		rv3d = context.region_data
		coord = (event.mouse_region_x, event.mouse_region_y)
		mouse_vec = Vector(coord)

		ray_origin = view3d_utils.region_2d_to_origin_3d(region, rv3d, coord)
		ray_target = view3d_utils.region_2d_to_vector_3d(region, rv3d, coord)

		ui_scale = getattr(context.preferences.view, "ui_scale", 1.0)
		icon_radius = 28.0 * ui_scale
		bone_radius = 16.0 * ui_scale

		best_candidate = None
		best_dist = 1e9

		# 1. Test Armatures / Skeletons by projecting bone segments to 2D
		for ob in context.view_layer.objects:
			if not ob.visible_get():
				continue
			if ob.type == "ARMATURE" and ob.data and hasattr(ob.data, "bones"):
				for bone in ob.data.bones:
					head_world = ob.matrix_world @ bone.head_local
					tail_world = ob.matrix_world @ bone.tail_local
					p1 = view3d_utils.location_3d_to_region_2d(region, rv3d, head_world)
					p2 = view3d_utils.location_3d_to_region_2d(region, rv3d, tail_world)
					if p1 is not None and p2 is not None:
						dist_2d = dist_point_to_segment_2d(mouse_vec, p1, p2)
						if dist_2d < bone_radius:
							mid_3d = 0.5 * (head_world + tail_world)
							dist_3d = (ray_origin - mid_3d).length
							# Slight depth bias to pick bones visible through meshes
							if (dist_3d - 0.2) < best_dist:
								best_candidate = ob
								best_dist = dist_3d

		# 2. Test non-mesh entity origins (Empties, Lights, Cameras, Curves)
		for ob in context.view_layer.objects:
			if not ob.visible_get():
				continue
			if ob.type in {"LIGHT", "CAMERA", "EMPTY", "SPEAKER", "LIGHT_PROBE", "CURVE", "FONT", "SURFACE"}:
				center_world = ob.matrix_world.translation
				screen_pos = view3d_utils.location_3d_to_region_2d(region, rv3d, center_world)
				if screen_pos is not None:
					dist_2d = (mouse_vec - screen_pos).length
					if dist_2d < icon_radius:
						dist_3d = (ray_origin - center_world).length
						if dist_3d < best_dist:
							best_candidate = ob
							best_dist = dist_3d

		# 3. Test polygonal meshes via CPU raycasting
		depsgraph = context.view_layer.depsgraph
		hit, location, normal, index, hit_obj, matrix = context.scene.ray_cast(depsgraph, ray_origin, ray_target)
		if hit and hit_obj:
			hit_dist = (ray_origin - location).length
			if hit_dist < best_dist:
				best_candidate = getattr(hit_obj, "original", hit_obj)
				best_dist = hit_dist

		# Handle selection state updates
		shift_held = event.shift or self.extend or self.toggle
		ctrl_held = event.ctrl or self.deselect

		if best_candidate is not None:
			if ctrl_held:
				best_candidate.select_set(False)
			elif shift_held:
				is_sel = best_candidate.select_get()
				best_candidate.select_set(not is_sel)
				if not is_sel:
					context.view_layer.objects.active = best_candidate
			else:
				for ob in context.selected_objects:
					if ob != best_candidate:
						ob.select_set(False)
				best_candidate.select_set(True)
				context.view_layer.objects.active = best_candidate
		else:
			if not shift_held and not ctrl_held:
				bpy.ops.object.select_all(action="DESELECT")

		return {"FINISHED"}

class VIEW3D_OT_legacy_toggle_overlays(bpy.types.Operator):
	"""Toggle viewport overlays safely"""
	bl_idname = "view3d.legacy_toggle_overlays"
	bl_label = "Toggle Overlays"
	bl_options = {"INTERNAL"}

	def execute(self, context):
		prefs = get_preferences(context)
		space = getattr(context, "space_data", None)
		if not space or space.type != "VIEW_3D":
			return {"PASS_THROUGH"}
		if prefs and prefs.fix_rendered_overlays and space.shading.type == "RENDERED":
			self.report({"INFO"}, "Overlays locked in Rendered mode (Unsupported)")
			return {"CANCELLED"}
		space.overlay.show_overlays = not space.overlay.show_overlays
		return {"FINISHED"}

classes = (
	LegacyGPUFixPreferences,
	VIEW3D_OT_legacy_select,
	VIEW3D_OT_legacy_toggle_overlays,
)

def safe_timer():
	try:
		enforce_safe_settings()
	except Exception:
		pass
	return 0.5

def register():
	for cls in classes:
		bpy.utils.register_class(cls)
	bpy.app.handlers.load_post.append(on_load_post)
	enforce_safe_settings()
	apply_keymap_changes()
	patch_ui()
	if not bpy.app.timers.is_registered(safe_timer):
		bpy.app.timers.register(safe_timer, persistent=True)

def unregister():
	if bpy.app.timers.is_registered(safe_timer):
		bpy.app.timers.unregister(safe_timer)
	unpatch_ui()
	revert_keymap_changes()
	try:
		wm = bpy.context.window_manager
		if wm:
			for window in wm.windows:
				if window.screen:
					for area in window.screen.areas:
						if area.type == "VIEW_3D":
							for space in area.spaces:
								if space.type == "VIEW_3D":
									ptr = space.as_pointer()
									if ptr in saved_overlay_states:
										was_active = saved_overlay_states.pop(ptr)
										if was_active:
											space.overlay.show_overlays = True
	except Exception:
		pass
	saved_overlay_states.clear()
	if on_load_post in bpy.app.handlers.load_post:
		bpy.app.handlers.load_post.remove(on_load_post)
	for cls in reversed(classes):
		bpy.utils.unregister_class(cls)
