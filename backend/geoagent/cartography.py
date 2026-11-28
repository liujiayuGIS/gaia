"""One validated layout specification for preview and PNG/JPEG/TIFF/SVG/PDF export."""
from __future__ import annotations
import io
import math
import os
import tempfile
import threading
import uuid
from pathlib import Path
os.environ.setdefault('MPLCONFIGDIR',str(Path(tempfile.gettempdir())/'geoagent-matplotlib'))
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.colors import LinearSegmentedColormap,Normalize
from matplotlib.patches import Patch
import numpy as np
import rasterio
from rasterio.vrt import WarpedVRT
from pyproj import Transformer
from pydantic import BaseModel,ConfigDict,Field,model_validator
from typing import Literal
from .formats import frame,raster_path,raster_preview
from .store import now
from .plugins.cartography_styles import validate_item_style
from .layout_spec import PROFILES,page_size
from .memory import Memory,digest

LOCK=threading.RLock()
for f in ['/System/Library/Fonts/Supplemental/Arial Unicode.ttf',str(Path(os.environ.get('SystemRoot','C:/Windows'))/'Fonts/msyh.ttc'),'/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc',str(Path(__file__).parent/'plugins/fonts/NotoSansCJKsc-Regular.otf')]:
    if Path(f).exists():
        font_manager.fontManager.addfont(f);matplotlib.rcParams['font.family']=font_manager.FontProperties(fname=f).get_name();break
matplotlib.rcParams['axes.unicode_minus']=False
matplotlib.rcParams['svg.fonttype']='path'
matplotlib.rcParams['pdf.fonttype']=42

class Layout(BaseModel):
    model_config=ConfigDict(extra='forbid')
    title: str=Field(default='空间分析成果图',max_length=120)
    subtitle: str=Field(default='GAIA',max_length=200)
    plugin_id: str=Field(default='auto',max_length=50)
    template_id: str | None=None
    template_bindings: dict[str,str]=Field(default_factory=dict)
    items: dict[str,dict]=Field(default_factory=dict)
    template: Literal['standard','choropleth','terrain']='standard'
    map_crs: str | None=Field(default=None,max_length=300)
    legend_title: str | None=Field(default=None,max_length=80)
    contour_interval: float=Field(default=200,ge=25,le=2000)
    context_layer_id: str | None=Field(default=None,max_length=100)
    focus_layer_id: str | None=Field(default=None,max_length=100)
    paper: Literal['A4','A3','custom']='A4'
    orientation: Literal['landscape','portrait']='landscape'
    output_profile: Literal['general','paper-single','paper-double','slides']='general'
    width_mm: float=Field(default=297,ge=60,le=600)
    height_mm: float=Field(default=210,ge=60,le=600)
    output_dpi: Literal[100,150,200,300]=150
    summary_text: str=Field(default='',max_length=300)
    comparison_layer_id: str | None=Field(default=None,max_length=100)
    class_breaks: list[float] | None=Field(default=None,min_length=2,max_length=8)
    north_arrow: bool=True
    north_position: Literal['top-left','top-right','bottom-left','bottom-right']='top-right'
    legend: bool=True
    legend_position: Literal['top-left','top-right','bottom-left','bottom-right','outside-right']='bottom-right'
    scale_bar: bool=True
    scale_position: Literal['top-left','top-right','bottom-left','bottom-right']='bottom-left'
    grid: bool=False
    source_note: str=Field(default='数据与处理记录保存在本地项目中',max_length=300)
    extent: list[float] | None=Field(default=None,min_length=4,max_length=4)
    font_family: str=Field(default='auto',min_length=1,max_length=100)
    north_style: Literal['arrow','triangle','rose','minimal']='arrow'
    north_color: str=Field(default='#263b43',pattern=r'^#[0-9a-fA-F]{6}$')
    scale_style: Literal['Single Box','Double Box','Line Ticks Middle','Line Ticks Down','Line Ticks Up','stepped','hollow','Numeric']='Single Box'
    scale_units: Literal['m','km']='km'
    scale_segments: int=Field(default=2,ge=1,le=10)
    terrain_palette: Literal['terrain','earth','bluegreen','viridis','gray']='terrain'
    terrain_reverse: bool=False
    terrain_hillshade: bool=True
    terrain_contours: bool=True
    legend_precision: int=Field(default=0,ge=0,le=3)

    @model_validator(mode='after')
    def validate_breaks(self):
        edges=self.class_breaks
        if edges and (not all(math.isfinite(x) for x in edges) or any(a>=b for a,b in zip(edges,edges[1:]))):
            raise ValueError('固定分级断点必须是严格递增的有限数值。')
        return self


def get_layout(store):
    return Layout.model_validate(store.setting('layout',{})).model_dump()


def update_layout(store,changes):
    with store.lock:
        value=configure_layout(store,get_layout(store),changes)
        return store.put_object('settings','layout',value)


def configure_layout(store,current,changes):
    changes=dict(changes)
    profile=changes.get('output_profile')
    if profile in PROFILES and profile!=current.get('output_profile'):
        preset={k:v for k,v in PROFILES[profile].items() if k!='label'}
        changes={'paper':'custom','legend_position':'outside-right',**preset,**changes}
    if 'paper' in changes and changes['paper']!='custom':changes['output_profile']='general'
    if 'width_mm' in changes or 'height_mm' in changes:
        if not profile:changes['output_profile']='general'
    layout=Layout.model_validate({**current,**changes})
    old_size=page_size(current);new_size=page_size(layout.model_dump())
    if old_size!=new_size and 'items' not in changes:
        sx,sy=(new/old for new,old in zip(new_size,old_size))
        for item in layout.items.values():
            for key,scale in [('x',sx),('width',sx),('y',sy),('height',sy)]:
                if key in item:item[key]=float(item[key])*scale
    for key,id in [('legend_position','legend'),('north_position','north_arrow'),('scale_position','scale_bar')]:
        if key in changes and id in layout.items and 'items' not in changes:
            layout.items[id].pop('x',None);layout.items[id].pop('y',None)
    import re
    if len(layout.items)>100:raise ValueError('布局元素上限100个。')
    for id,item in layout.items.items():
        validate_item_style(item)
        if not re.fullmatch(r'[a-zA-Z0-9_-]{1,80}',id):raise ValueError('布局元素ID格式无效。')
        for key in ('x','y','width','height','rotation','z','font_size'):
            if key in item:
                value=float(item[key])
                if not math.isfinite(value) or abs(value)>10000:raise ValueError('布局位置与大小必须是有限数值。')
                if key in ('width','height','font_size') and value<=0:raise ValueError('布局尺寸和字号必须大于0。')
        if 'text' in item and len(str(item['text']))>4000:raise ValueError('元素文本超过4000字符。')
        if 'picture_path' in item:raise ValueError('图片请使用上传资源ID。')
        if 'map_extent' in item:
            e=item['map_extent']
            if len(e)!=4 or not all(math.isfinite(float(x)) for x in e) or not(e[0]<e[2] and e[1]<e[3]):raise ValueError('地图框范围无效。')
    if layout.map_crs:
        from pyproj import CRS
        try:CRS.from_user_input(layout.map_crs)
        except Exception:raise ValueError('无法识别出图投影，请填写有效 EPSG 编码。') from None
    if layout.extent:
        x0,y0,x1,y1=layout.extent
        if not(-180<=x0<x1<=180 and -85<=y0<y1<=85):raise ValueError('出图范围必须是有效 WGS84 边界。')
    requested={layout.font_family}|{i['font_family'] for i in layout.items.values() if 'font_family' in i}
    requested.discard('auto')
    existing={current.get('font_family')}|{i.get('font_family') for i in current.get('items',{}).values()}
    if requested-existing:
        available={x['family'] for x in layout_styles(store)['fonts']}
        if requested-available-existing:raise ValueError('字体未安装：'+', '.join(sorted(requested-available-existing))+'。请从实际字体目录选择。')
    return layout.model_dump()


def layout_styles(store):
    from .plugins import PluginManager
    plugin=PluginManager(store).get('qgis')
    return {**plugin.layout_styles(),'output_profiles':PROFILES}


def update_layout_element(store,element_id,changes):
    current=get_layout(store)
    known={'main_map','title','subtitle','source','legend','north_arrow','scale_bar','overview_map','overview_title'}|set(current['items'])
    if element_id not in known:
        from .plugins import PluginManager
        plugin=PluginManager(store).choose('cartography',current['plugin_id'])
        known.update(x['id'] for x in plugin.scene(store,current,store.ordered_layers())['elements'])
    if element_id not in known:raise ValueError('布局中没有该元素，请先读取实际元素目录。')
    items={**current['items'],element_id:{**current['items'].get(element_id,{}),**changes}}
    return update_layout(store,{'items':items})


def position(value):
    return {'top-left':(.07,.9),'top-right':(.93,.9),'bottom-left':(.07,.09),'bottom-right':(.93,.09)}[value]


def render_map(store,fmt='svg',dpi=150,layer_ids=None,overrides=None,preview=False,evidence=None,*,snapshot=None,project_layers=None):
    if fmt not in ('png','jpeg','jpg','tiff','tif','svg','pdf'):raise ValueError('支持 PNG、JPEG、TIFF、SVG 和 PDF。')
    if dpi not in (100,150,200,300):raise ValueError('DPI 支持 100、150、200、300。')
    snapshot=snapshot or map_snapshot(store,layer_ids,overrides)
    layout,layers,selected=snapshot
    config=Layout.model_validate(layout)
    if not layers:raise ValueError('请先导入或生成可见图层。')
    if config.plugin_id!='python':
        from .plugins import PluginManager
        renderer=PluginManager(store).choose('cartography',config.plugin_id)
        if renderer.id=='qgis':
            content=renderer.render(store,config,fmt,dpi,project_layers or layers,
                                    preview=preview,map_layer_ids=selected,audit=evidence is not None)
        elif renderer.id!='python':
            content=renderer.render(store,config,fmt,dpi,[x for x in layers if x['id'] in selected],preview=preview)
        if renderer.id!='python':
            if evidence is not None:evidence.update(getattr(renderer,'render_evidence',{}))
            return content
    if evidence is not None:evidence['plugin_id']='python'
    advanced=(config.font_family!='auto' or config.north_style!='arrow' or config.north_color!='#263b43' or config.scale_style!='Single Box' or config.scale_units!='km' or config.scale_segments!=2 or config.terrain_palette!='terrain' or config.terrain_reverse or not config.terrain_hillshade or not config.terrain_contours or config.legend_precision!=0 or any(set(x)&{'north_style','scale_style','scale_units','scale_segments','legend_columns','font_family','font_weight','italic'} for x in config.items.values()))
    if advanced or config.comparison_layer_id or config.class_breaks or config.summary_text:
        raise ValueError('当前高级制图样式需要 QGIS 渲染器，请将制图插件切换为 QGIS 或自动。')
    if config.template!='standard':
        from .professional import render
        return render(store,config,layers,fmt,dpi)
    dimensions=tuple(mm/25.4 for mm in page_size(layout))
    layers=[layer for layer in layers if layer['id'] in selected]
    text_scale=min(1,dimensions[0]/8.3)
    with LOCK:
        fig=plt.figure(figsize=dimensions,facecolor='white');ax=fig.add_axes([.07,.12,.86,.73]);ax.set_facecolor('#f5f8fa')
        patches=[];colorbar=None
        try:
            for index,layer in enumerate(reversed(layers),start=1):
                # Keep the entire data stack beneath map furniture and axes.
                z=index/(len(layers)+1)
                if layer.get('kind')=='raster':
                    with rasterio.open(raster_path(store,layer['id'])) as src,WarpedVRT(src,crs='EPSG:3857') as vrt:
                        from PIL import Image
                        rgba=np.asarray(Image.open(io.BytesIO(raster_preview(store,layer['id'],1600,color=layer['style'].get('color','#3c83b7')))))
                        ax.imshow(rgba,extent=[vrt.bounds.left,vrt.bounds.right,vrt.bounds.bottom,vrt.bounds.top],origin='upper',alpha=layer['style'].get('opacity',.85),zorder=z)
                else:
                    gdf=frame(store,layer['id']).to_crs(3857)
                    if gdf.empty:continue
                    style=layer['style'];color=style.get('color','#397eab');field=style.get('field')
                    options={'ax':ax,'edgecolor':color,'linewidth':.7,'alpha':style.get('opacity',.25 if gdf.geom_type.str.contains('Polygon').all() else 1),'markersize':38,'zorder':z}
                    if gdf.geom_type.str.contains('Point').all():options.update(alpha=style.get('opacity',1),edgecolor='white',linewidth=.8)
                    if field and field in gdf:
                        from pandas.api.types import is_numeric_dtype
                        if is_numeric_dtype(gdf[field]) and style.get('classification')!='categorical':
                            cmap=LinearSegmentedColormap.from_list('layer',['#d8e8f2',color]);gdf.plot(column=field,cmap=cmap,**options)
                            if gdf[field].notna().any():
                                colorbar=(cmap,Normalize(float(gdf[field].min()),max(float(gdf[field].max()),float(gdf[field].min())+1)),field)
                        else:
                            categories=gdf[field].astype('string').fillna('无值')
                            labels=sorted(categories.unique())
                            if len(labels)>12:categories=categories.where(categories.isin(labels[:12]),'其他')
                            gdf.assign(gaia_category=categories).plot(column='gaia_category',categorical=True,cmap='tab20',**options)
                            colors=plt.get_cmap('tab20',categories.nunique())
                            patches[0:0]=[Patch(facecolor=colors(i),label=label) for i,label in enumerate(sorted(categories.unique()))]
                    else:gdf.plot(color=color,**options)
                    if style.get('labels','站' in layer['name']) and 'name' in gdf.columns and len(gdf)<=50:
                        for _,r in gdf.iterrows():
                            p=r.geometry.representative_point();ax.annotate(str(r['name']),[p.x,p.y],xytext=(4,5),textcoords='offset points',fontsize=7,color='#213b51',zorder=z+.1/(len(layers)+1))
                patches.insert(0,Patch(facecolor=layer['style'].get('color','#397eab'),label=layer['name']))
            if config.extent:
                x0,y0,x1,y1=Transformer.from_crs(4326,3857,always_xy=True).transform_bounds(*config.extent)
                ax.set_xlim(x0,x1);ax.set_ylim(y0,y1)
            ax.margins(.07);ax.set_aspect('equal',adjustable='box')
            if config.grid:ax.grid(alpha=.2,linewidth=.5)
            else:ax.set_xticks([]);ax.set_yticks([])
            ax.set_xlabel('Easting (m)' if config.grid else '');ax.set_ylabel('Northing (m)' if config.grid else '')
            for spine in ax.spines.values():spine.set_color('#b9c9d5');spine.set_linewidth(.8)
            fig.text(.07,.92,config.title,fontsize=20*text_scale,color='#18364d',weight='bold')
            fig.text(.07,.877,config.subtitle,fontsize=max(6,9*text_scale),color='#718595')
            if config.north_arrow:
                x,y=position(config.north_position);ax.annotate('',xy=(x,y+.035),xytext=(x,y-.055),xycoords='axes fraction',arrowprops={'facecolor':'#17364c','edgecolor':'#17364c','width':3,'headwidth':10});ax.text(x,y+.055,'N',transform=ax.transAxes,ha='center',fontsize=12,weight='bold',color='#17364c')
            if config.scale_bar:
                x0,x1=ax.get_xlim();y0,y1=ax.get_ylim();_,lat=Transformer.from_crs(3857,4326,always_xy=True).transform((x0+x1)/2,(y0+y1)/2)
                ground=(x1-x0)*math.cos(math.radians(lat));rough=ground*.18;power=10**math.floor(math.log10(max(rough,1e-6)));length=max(v*power for v in (1,2,5) if v*power<=rough) if rough>=power else power
                span=length/ground;x,y=position(config.scale_position);left=x if x<.5 else x-span
                ax.plot([left,left+span],[y,y],transform=ax.transAxes,color='#17364c',lw=2.5);ax.plot([left,left],[y-.01,y+.01],transform=ax.transAxes,color='#17364c',lw=1);ax.plot([left+span,left+span],[y-.01,y+.01],transform=ax.transAxes,color='#17364c',lw=1)
                ax.text(left+span/2,y+.025,f'{length/1000:g} km' if length>=1000 else f'{length:g} m',transform=ax.transAxes,ha='center',fontsize=8,color='#17364c')
            if config.legend:
                if colorbar:
                    cmap,norm,label=colorbar;cbax=fig.add_axes([.72,.055,.20,.012]);fig.colorbar(matplotlib.cm.ScalarMappable(norm=norm,cmap=cmap),cax=cbax,orientation='horizontal',label=label);cbax.tick_params(labelsize=7)
                loc={'top-left':'upper left','top-right':'upper right','bottom-left':'lower left','bottom-right':'lower right','outside-right':'upper right'}[config.legend_position]
                ax.legend(handles=patches,loc=loc,fontsize=6,framealpha=.9,edgecolor='#dce5eb')
            fig.text(.07,.065,config.source_note,fontsize=7,color='#7b8a96')
            fig.text(.07,.041,'显示投影 EPSG:3857 · 比例尺按地图中心纬度换算 · 指北针为真北',fontsize=6,color='#99a6af')
            output=io.BytesIO();fig.savefig(output,format=fmt,dpi=dpi,facecolor='white');return output.getvalue()
        finally:plt.close(fig)


def map_snapshot(store,layer_ids=None,changes=None,base=None):
    with store.lock:
        current=base['layout'] if base else get_layout(store)
        layout=configure_layout(store,current,changes) if changes else current
        layers=base['snapshot_layers'] if base else store.ordered_layers()
        by_id={x['id']:x for x in layers}
        selected=layer_ids if layer_ids is not None else base['map_layer_ids'] if base else [
            x['id'] for x in layers if x['style'].get('visible',True) and x['id']!=layout.get('comparison_layer_id')]
        fixed=layout.get('items',{}).get('main_map',{}).get('layer_ids') or (
            [layout['focus_layer_id']] if layout.get('focus_layer_id') else [])
        # Explicit export selection takes precedence over the workspace's focused map layer.
        if layer_ids is not None:
            layout={**layout,'focus_layer_id':None,'items':{**layout.get('items',{})}}
            if 'main_map' in layout['items']:
                layout['items']['main_map']={k:v for k,v in layout['items']['main_map'].items() if k!='layer_ids'}
        selected=list(dict.fromkeys(fixed if fixed and layer_ids is None else selected))
        if layout.get('comparison_layer_id') in selected:
            raise ValueError('对照图层与主图层重复，请选择不同的数据。')
        references=set(selected)
        references.update(id for id in (layout.get('context_layer_id'),layout.get('comparison_layer_id')) if id)
        for spec in layout.get('items',{}).values():references.update(spec.get('layer_ids',[]))
        if not selected or not references<=by_id.keys():
            raise ValueError('请先选择有效的制图图层；部分布局引用已失效。')
        return layout,[x for x in layers if x['id'] in references],selected


def exported_map(store,export_id):
    item=store.object('exports',export_id)
    if not item.get('snapshot_layers') or not item.get('map_review_id'):
        raise ValueError('此地图没有可以继续编辑的布局快照，请重新导出。')
    return item


def use_export_layout(store,export_id):
    item=exported_map(store,export_id)
    layout=item['layout']
    for layer in item['snapshot_layers']:
        id=layer['id']
        if Memory(store).fingerprint(id)[0]!=item['layer_versions'][id]:
            raise ValueError('此成果的数据已变化，请使用原文件或从当前图层重新设计。')
    specs=layout.get('items',{})
    return update_layout(store,{**layout,'items':{**specs,
        'main_map':{**specs.get('main_map',{}),'layer_ids':item['map_layer_ids']}}})


def export_map(store,fmt='pdf',dpi=None,layer_ids=None,run_id=None,*,changes=None,base_export_id=None):
    return export_maps(store,[fmt],dpi,layer_ids,run_id,changes=changes,base_export_id=base_export_id)['maps'][0]


def export_maps(store,formats,dpi=None,layer_ids=None,run_id=None,*,changes=None,base_export_id=None):
    """Export one frozen layout as one or more files, sharing a native project."""
    from .validation import export_format
    from .map_quality import create_audit,export_readback
    from .plugins import PluginManager
    formats=list(dict.fromkeys('tiff' if str(value).lower()=='tif' else export_format(value) for value in formats))
    if not formats or not set(formats)<={'pdf','svg','png','jpeg','tiff'}:
        raise ValueError('请选择 PDF、SVG、PNG、JPG 或 TIFF。')
    base=exported_map(store,base_export_id) if base_export_id else None
    if base and layer_ids is not None:raise ValueError('从已有地图另存时使用原图层；如需换数据，请新建出图。')
    with store.lock:
        snapshot=map_snapshot(store,layer_ids,changes,base)
        project_layers=store.ordered_layers() if not base and layer_ids is None else None
    layout,layers,selected=snapshot
    dpi=dpi if dpi is not None else layout['output_dpi']
    if dpi not in (100,150,200,300):raise ValueError('DPI 支持 100、150、200、300。')
    memory=Memory(store)
    def versions():return {x['id']:memory.fingerprint(x['id'],include_removed=True)[0] for x in layers}
    hashes=versions()
    if base and any(base['layer_versions'].get(id)!=value for id,value in hashes.items()):
        raise ValueError('原地图使用的数据版本已变化，请从有效图层重新出图。')
    renderer=PluginManager(store).choose('cartography',layout['plugin_id']) if len(formats)>1 and layout['plugin_id']!='python' else None
    project_payload=None
    if renderer and renderer.id=='qgis':
        renders,project_payload=renderer.render_many(store,layout,formats,dpi,project_layers or layers,selected)
    else:
        renders={}
        for fmt in formats:
            evidence={}
            renders[fmt]=(render_map(store,fmt,dpi,evidence=evidence,snapshot=snapshot,project_layers=project_layers),evidence)
            project_payload=evidence.pop('project_payload',None) or project_payload
    suffix=' · '+PROFILES[layout['output_profile']]['label'] if base and layout['output_profile'] in PROFILES and base['layout']['output_profile']!=layout['output_profile'] else ''
    name=layout['title']+suffix
    folder=store.root/'exports';folder.mkdir(exist_ok=True)
    batch_id=uuid.uuid4().hex if len(formats)>1 else None
    layout_hash=digest(layout)
    outputs=[]
    with tempfile.TemporaryDirectory(dir=folder) as scratch:
        for fmt in formats:
            content,evidence=renders[fmt]
            extension='jpg' if fmt=='jpeg' else fmt
            export_id=uuid.uuid4().hex;path=folder/f'{export_id}.{extension}'
            item={'id':export_id,'name':name+'.'+extension,'format':fmt,'dpi':dpi,'created_at':now(),'run_id':run_id,
                  'role':'map','plugin_id':evidence.pop('plugin_id',layout['plugin_id']),'url':f'/api/exports/{export_id}/download',
                  'layout':layout,'layout_hash':layout_hash,'path':str(path.relative_to(store.root)),
                  'snapshot_layers':layers,'map_layer_ids':selected,'layer_versions':hashes,
                  'based_on_export_id':base_export_id,'batch_id':batch_id}
            preview=export_readback(content,fmt,evidence,layout,Path(scratch)/f'{fmt}-preview.png')
            if preview is None and not evidence.get('preview_path'):
                preview=Path(scratch)/f'{fmt}-preview.png'
                preview.write_bytes(render_map(store,'png',150,preview=True,snapshot=snapshot))
            outputs.append((item,content,evidence,preview))
        if hashes!=versions():raise ValueError('渲染期间图层文件发生变化，导出取消。')
        maps=[]
        for item,content,evidence,preview in outputs:
            audit=create_audit(store,evidence,layout,run_id,item['id'],preview)
            (store.root/item['path']).write_bytes(content)
            maps.append({**item,'map_review_id':audit['id'],'quality':{'cartography':audit['report']},
                         'preview_url':audit['preview_url'],'sha256':audit['evidence']['artifact_sha256']})
    if project_payload:
        from .plugins.qgis_plugin import QGISPlugin
        project=QGISPlugin().record_project(store,project_payload,name,layout,run_id=run_id,parent_export_id=maps[0]['id'])
        for item in maps:item.update(project_id=project['id'],artifacts=project['artifacts'])
    for item in maps:store.put_object('exports',item['id'],item)
    bundle=None
    if batch_id:
        import zipfile
        path=folder/f'{batch_id}.zip'
        with zipfile.ZipFile(path,'w',zipfile.ZIP_DEFLATED) as archive:
            for item in maps:
                file=store.root/item['path']
                archive.write(file,'map'+file.suffix)
        bundle=store.put_object('exports',batch_id,{
            'id':batch_id,'batch_id':batch_id,'role':'map_bundle','name':name+' · 多格式.zip','format':'zip',
            'path':str(path.relative_to(store.root)),'url':f'/api/exports/{batch_id}/download','run_id':run_id,
            'layout_hash':layout_hash,'created_at':now()})
    if run_id:
        for old in store.objects('exports'):
            if old.get('run_id')!=run_id or old.get('superseded_by') or not old.get('map_review_id'):continue
            replacement=next((item for item in maps if all(old.get(key)==item.get(key) for key in (
                'format','name','layer_versions','map_layer_ids','based_on_export_id')) and old['id']!=item['id']),None)
            if not replacement:continue
            review=store.object('map_reviews',old['map_review_id'])
            if not review['report']['errors'] and review['visual_review']['status']!='needs_revision':continue
            old['superseded_by']=replacement['id'];store.put_object('exports',old['id'],old)
            if old.get('batch_id'):
                bundle_old=store.object('exports',old['batch_id'])
                store.put_object('exports',bundle_old['id'],{**bundle_old,'superseded_by':replacement['id']})
            else:
                for artifact in old.get('artifacts',[]):
                    store.put_object('exports',artifact['id'],{**artifact,'superseded_by':replacement['id']})
    return {'maps':maps,'bundle':bundle}
