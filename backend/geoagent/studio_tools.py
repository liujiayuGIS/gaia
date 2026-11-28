"""Studio capability plugins bound to the common typed tool runtime."""
from __future__ import annotations
from typing import Any
from pydantic import Field
from . import formats,algorithms,cartography,workflows
from .spatial_contracts import SpatialContext,contract

EDIT_MAP_TOOLS={'get_layout','get_layout_styles','export_map','inspect_map','record_map_review',
                'confirm_task','set_acceptance','update_task_plan','update_task_step'}

def install(registry,Tool,Args):
    from .task_input import install as install_task_input
    install_task_input(registry,Tool,Args)
    store=registry.store
    class Search(Args):
        query: str=''
    class Algorithm(Args):
        algorithm_id: str
    class RunAlgorithm(Algorithm):
        arguments: dict[str,Any]
        context: SpatialContext | None=None
    class Asset(Args):
        asset_id: str
    class Import(Asset):
        resource: str | None=None
        sublayer: str | None=None
        source_crs: str | None=None
        encoding: str | None=Field(default=None,max_length=64)
        repair_truncated_fields: bool=True
    class Layout(Args):
        changes: dict[str,Any]
    class LayoutElement(Layout):
        element_id: str
    class ExportedLayout(Args):
        base_export_id: str | None=None
    class ExportMap(ExportedLayout):
        format: str='pdf'
        formats: list[str] | None=Field(default=None,min_length=1,max_length=5)
        dpi: int | None=None
        layer_ids: list[str] | None=None
        changes: dict[str,Any] | None=None
    class ExportData(Args):
        layer_id: str
        format: str='gpkg'
        target_crs: str | None=None
    class PlannedStep(Args):
        title: str=Field(min_length=1,max_length=160)
        tool: str | None=None
    class Plan(Args):
        steps: list[str | PlannedStep]=Field(min_length=1,max_length=20)
    class MapView(Args):
        layer_id: str
    class SaveWorkflow(Args):
        name: str
        nodes: list[dict[str,Any]]
    class RunWorkflow(Args):
        workflow_id: str
    class Query(Args):
        layer_id: str
        limit: int=Field(default=20,ge=1,le=100)
    def search(a,r):
        from .plugins import PluginManager
        matches=PluginManager(store).algorithms(a.query)
        return [{k:v for k,v in x.items() if k in ('id','name','category','plugin_id','output')} for x in matches[:40]]
    def export_data(a,r):
        import uuid
        from .store import now
        from .memory import Memory
        from .validation import export_format
        meta=store.get_layer(a.layer_id)
        fmt=export_format(a.format)
        if meta.get('kind')=='raster':
            if fmt not in ('tif','tiff'):raise ValueError('原始栅格导出请使用 tif。')
            fmt='tif'
            if a.target_crs:raise ValueError('请先重投影栅格再导出。')
            path=formats.raster_path(store,a.layer_id)
        else:path=formats.export_vector(store,a.layer_id,fmt,a.target_crs)
        export_id=uuid.uuid4().hex
        relative=str(path.relative_to(store.root))
        return store.put_object('exports',export_id,{
            'id':export_id,'name':meta['name']+path.suffix,'path':relative,'format':fmt,'role':'data',
            'url':f'/api/exports/{export_id}/download','run_id':r,'created_at':now(),
            'source_layer_id':a.layer_id,'source_hash':Memory(store).fingerprint(a.layer_id)[0]})
    def plan(a,r):
        requested=[{'title':x,'status':'pending'} if isinstance(x,str) else
                   {**x.model_dump(exclude_none=True),'status':'pending'} for x in a.steps]
        if any(x.get('tool') and x['tool'] not in registry.tools for x in requested):
            raise ValueError('计划中指定的工具未注册。')
        old=store.setting('plan:'+r,{}).get('steps',[])
        if old and [(x['title'],x.get('tool')) for x in old]!=[(x['title'],x.get('tool')) for x in requested]:
            raise ValueError('已有执行计划；请更新具体步骤并关联执行证据。')
        steps=old or requested
        store.put_object('settings','plan:'+r,{'steps':steps})
        store.event(r,'plan_updated',{'steps':steps})
        return {'steps':steps}
    def map_view(a,r):
        meta=store.get_layer(a.layer_id)
        return store.put_object('settings','map_command',{'id':__import__('uuid').uuid4().hex,'bounds':meta['bounds']})
    def query(a,r):
        if store.get_layer(a.layer_id).get('kind')=='raster':return store.get_layer(a.layer_id)
        features=store.data(a.layer_id)['features']
        return {'total':len(features),'features':features[:a.limit]}
    def bound_map(a,r):
        try:selected=store.run(r).get('map_export_id')
        except KeyError:selected=None
        if selected and a.base_export_id and selected!=a.base_export_id:
            raise ValueError('请使用会话中选中的地图成果。')
        return selected or a.base_export_id
    def get_layout(a,r):
        id=bound_map(a,r)
        return cartography.exported_map(store,id)['layout'] if id else cartography.get_layout(store)
    def export_map(a,r):
        files=cartography.export_maps(store,a.formats or [a.format],a.dpi,a.layer_ids,r,changes=a.changes,base_export_id=bound_map(a,r))
        maps=[{k:v for k,v in item.items() if k!='snapshot_layers'} for item in files['maps']]
        if len(maps)==1:return maps[0]
        shared=maps[0].get('artifacts',[])
        checks=[item['quality']['cartography'] for item in maps]
        return {'maps':maps,'bundle':files['bundle'],
                'artifacts':maps+shared+[files['bundle']],
                'quality':{'cartography':{key:list(dict.fromkeys(value for report in checks for value in report.get(key,[])))
                                          for key in ('errors','warnings','unverified')}}}
    registry.register(Tool('search_algorithms','检索可用 GIS 算法目录；返回真实输入参数与输出契约。',Search,search))
    registry.register(Tool('get_algorithm','读取算法的完整参数、空间语义前提和独立核验范围。',Algorithm,lambda a,r:{**algorithms.get_spec(a.algorithm_id),'spatial_contract':contract(a.algorithm_id)}))
    registry.register(Tool('run_algorithm','执行已注册算法。先检查输入；严格按 get_algorithm 参数传入。结果保存为新图层并附加血缘。',RunAlgorithm,lambda a,r:(__import__('geoagent.plugins',fromlist=['PluginManager']).PluginManager(store).execute(a.algorithm_id,a.arguments,r,registry._local.cancel) if ':' in a.algorithm_id else algorithms.run_algorithm(store,a.algorithm_id,a.arguments,r)),True))
    registry.register(Tool('list_imports','列出用户已上传到数据收件箱的资产与可导入子资源；不读取宿主机任意目录。',Args,lambda a,r:store.objects('assets')))
    registry.register(Tool('inspect_import','检查待导入数据的文件、驱动、坐标系和子图层。',Asset,lambda a,r:store.object('assets',a.asset_id)))
    def import_data(a,r):
        result=formats.import_asset(store,a.asset_id,a.resource,a.source_crs,a.sublayer,r,a.encoding,a.repair_truncated_fields)
        return {**result,'layer_id':result['id']}
    registry.register(Tool('import_data','导入已上传资产；多资源/子图层需指定，缺少 CRS 需用户明确。SHP 按声明读取编码，必要时用 encoding 指定实际编码；截断字段名可生成有记录的安全别名，不能猜测其含义。',Import,import_data,True))
    registry.register(Tool('get_layout','读取当前出图布局；可用 base_export_id 读取已有成果的版式。',ExportedLayout,get_layout))
    registry.register(Tool('get_layout_styles','读取真实可用的制图样式：QGIS比例尺样式、指北针造型、高程色带和本机字体；更改字体前先读此目录，不能编造已安装字体。',Args,lambda a,r:cartography.layout_styles(store)))
    registry.register(Tool('update_layout_element','修改单个布局元素，合并保存并保留其他元素与位置。element_id常用title/subtitle/source/legend/north_arrow/scale_bar；changes支持位置、font_family(必须已安装)/font_size/font_weight(400/500/600/700)/italic/color、north_style/north_color、scale_style/scale_units(m/km)/scale_segments(1–10)、legend_columns(1–4)/title。先get_layout_styles和get_layout；样式与手动编辑共用并用于真实导出。',LayoutElement,lambda a,r:cartography.update_layout_element(store,a.element_id,a.changes),True))
    registry.register(Tool('update_layout','设置制图布局。先get_layout_styles读取样式目录。新增 font_family(auto或已安装字体)、north_style(arrow/triangle/rose/minimal)、north_color(#RRGGBB)、scale_style(使用目录ID)、scale_units(m/km)、scale_segments(1–10)、terrain_palette(terrain/earth/bluegreen/viridis/gray)、terrain_reverse、terrain_hillshade、terrain_contours、legend_precision(0–3)。单个元素样式优先用update_layout_element，避免覆盖其他元素。支持 template(standard/choropleth/terrain)、focus_layer_id、map_crs(米制投影)、legend_title、contour_interval(25–2000米)、context_layer_id(定位插图矢量层)，以及 title/subtitle/paper(A4/A3)/orientation/north_arrow/north_position/legend/legend_position/scale_bar/scale_position/grid/source_note/extent。位置使用 top-left/top-right/bottom-left/bottom-right；专业模板图例可用 outside-right。专业模板需横向纸张；choropleth 主图层需 style_layer 的数值 field；terrain 主图层需米制高程 DEM。',Layout,lambda a,r:cartography.update_layout(store,a.changes),True))
    registry.register(Tool('export_map','导出真实 PNG/JPG/TIFF/SVG/PDF；使用 format 导出一种格式，formats 一次导出多种格式并提供 ZIP。原生 QGIS 同时交付可编辑工程包。修改直接写 changes，位置 top-left/top-right/bottom-left/bottom-right/outside-right(图例)。output_profile=paper-single/paper-double/slides; 自定义 paper=custom 配 width_mm/height_mm。summary_text 为已知摘要，comparison_layer_id 为对照图层，class_breaks 为数值断点。base_export_id 另存同一张图时复用图层和样式。',ExportMap,export_map,True))
    registry.register(Tool('export_data','导出矢量为 geojson/csv/gpkg/shp/fgb/parquet/kml/gml，栅格为 tif；实际支持以 GDAL 驱动为准。',ExportData,export_data,True))
    registry.register(Tool('update_task_plan','为多步任务记录简洁的可见计划。steps 中用 {title, tool} 绑定预期执行工具，例如导出地图对应 export_map；单纯描述可用字符串。',Plan,plan))
    registry.register(Tool('zoom_to_layer','定位地图到图层范围。',MapView,map_view,True))
    registry.register(Tool('query_features','按限制读取属性与少量几何样本；最多100条。',Query,query))

    registry.register(Tool('save_workflow','保存同项目可重放GIS工作流。nodes 每项包含 id、algorithm_id、arguments；下游可用 $node_id.layer_id 引用上游图层。最多12节点，拒绝循环依赖。',SaveWorkflow,lambda a,r:workflows.save(store,a.name,a.nodes),True))
    registry.register(Tool('list_workflows','列出已保存的同项目GIS工作流。',Args,lambda a,r:store.objects('workflows')))
    registry.register(Tool('run_workflow','重放已保存的确定性GIS工作流，每个节点独立校验并发布新图层。',RunWorkflow,lambda a,r:workflows.execute(store,registry,a.workflow_id,r,registry._local.cancel),True))

    registry.register(Tool('get_map_state','读取前端当前地图范围、中心和缩放级别；导出当前范围时将 bounds 传给 update_layout.extent。',Args,lambda a,r:store.setting('map_state',{})))
