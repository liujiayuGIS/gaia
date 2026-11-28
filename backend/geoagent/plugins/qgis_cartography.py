"""Native QGIS project, style, print-layout and editable-scene operations."""
import json
import math
import os
from pathlib import Path
import shutil
import zipfile
from qgis.core import *
from qgis.PyQt.QtCore import Qt, QRectF, QSize, QSizeF
from qgis.PyQt.QtGui import QColor, QFont, QFontDatabase, QFontMetrics, QPainter
from qgis.PyQt.QtXml import QDomDocument
from cartography_styles import catalog,PREFERRED_FONTS,FONT_LABELS,TERRAIN_PALETTES,north_svg

FONT='auto'
STYLE_CONFIG={}
_FONT_OPTIONS=None
_BUNDLED_FAMILIES=None
INK='#293941'
COLORS=['#edf3db','#c5d9ce','#8db3a4','#527e73','#265047']
CATEGORIES=['#0b7c75','#c76743','#4675a7','#785623','#8559a6','#667f30','#9c5261','#376477','#687884','#b58224','#5262a2','#475b45']
TERRAIN=['#536d50','#829e69','#bacb92','#e3d5a3','#c1a781','#aa8978','#d3c6bb','#f8f6f0']


def register_print_fonts():
    """Qt's Windows offscreen plugin may start with an empty font database."""
    global _BUNDLED_FAMILIES
    if _BUNDLED_FAMILIES is not None:return _BUNDLED_FAMILIES
    host=[Path('/System/Library/Fonts/Supplemental/Arial Unicode.ttf')]
    if os.name=='nt':
        windows_fonts=Path(os.environ.get('SystemRoot','C:/Windows'))/'Fonts'
        host.extend(windows_fonts/name for name in ('msyh.ttc','msyhbd.ttc','simsun.ttc','simhei.ttf','segoeui.ttf','segoeuib.ttf','arial.ttf','arialbd.ttf'))
    for path in host:
        try:
            if path.is_file():QFontDatabase.addApplicationFont(str(path))
        except OSError:pass
    bundled=set()
    for path in sorted((Path(__file__).parent/'fonts').glob('*.otf')):
        id=QFontDatabase.addApplicationFont(str(path))
        if id<0:raise ValueError('无法加载随附中文字体：'+path.name)
        bundled.update(QFontDatabase.applicationFontFamilies(id))
    if 'Noto Sans CJK SC' not in bundled:raise ValueError('缺少随附中文字体，请检查完整安装包。')
    _BUNDLED_FAMILIES=bundled
    return bundled


def font_catalog():
    global _FONT_OPTIONS
    if _FONT_OPTIONS is not None:return _FONT_OPTIONS
    bundled=register_print_fonts()
    families=set(QFontDatabase().families())
    if not families:raise ValueError('QGIS 未找到可用字体，请检查完整安装包。')
    preferred=[x for x in PREFERRED_FONTS if x in families]
    featured=preferred+[x for x in FONT_LABELS if x in families and x not in preferred]
    answer=catalog()
    actual=set(QgsApplication.scaleBarRendererRegistry().renderers())
    answer['scale_styles']=[x for x in answer['scale_styles'] if x['id'] in actual]
    default=preferred[0] if preferred else sorted(families)[0]
    metrics=QFontMetrics(QFont(default))
    answer.update(default_font=default,default_cjk=all(metrics.inFontUcs4(ord(c)) for c in '盖亚地理空间'),
        fonts=[{'family':x,'label':FONT_LABELS.get(x,x),'recommended':x in featured,'bundled':x in bundled} for x in featured+sorted(families-set(featured))])
    _FONT_OPTIONS=answer
    return answer


def font(size,family=None,weight=400,italic=False):
    options=font_catalog()
    selected=family or STYLE_CONFIG.get('font_family','auto')
    if selected=='auto':selected=options['default_font']
    if selected not in QFontDatabase().families():raise ValueError('字体未安装：'+selected)
    value=QFont(selected);value.setPointSizeF(float(size))
    weights=getattr(QFont,'Weight',QFont)
    value.setWeight(getattr(weights,{400:'Normal',500:'Medium',600:'DemiBold',700:'Bold'}[int(weight)]))
    value.setItalic(bool(italic));return value


def apply_scale_style(item,spec):
    style=spec.get('scale_style',STYLE_CONFIG.get('scale_style','Single Box'))
    if style not in QgsApplication.scaleBarRendererRegistry().renderers():raise ValueError('本机 QGIS 不支持该比例尺样式：'+style)
    item.setStyle(style)
    if item.style()!=style:raise ValueError('QGIS 未能应用比例尺样式：'+style)
    units=spec.get('scale_units',STYLE_CONFIG.get('scale_units','km'))
    meters=item.unitsPerSegment()*(1000 if item.units()==Qgis.DistanceUnit.Kilometers else 1)
    item.setUnits(Qgis.DistanceUnit.Kilometers if units=='km' else Qgis.DistanceUnit.Meters)
    item.setUnitLabel(units);item.setUnitsPerSegment(meters/(1000 if units=='km' else 1))
    item.setNumberOfSegments(int(spec.get('scale_segments',STYLE_CONFIG.get('scale_segments',2))))
    item.setFont(font(spec.get('font_size',item.font().pointSizeF()),spec.get('font_family'),spec.get('font_weight',400)))
    numeric=QgsBasicNumericFormat();numeric.setShowThousandsSeparator(False);numeric.setNumberDecimalPlaces(2);numeric.setShowTrailingZeros(False)
    item.setNumericFormat(numeric)
    if 'color' in spec:
        item.setFontColor(QColor(spec['color']))
        item.setLineSymbol(QgsLineSymbol.createSimple({'line_color':spec['color'],'line_width':'.25'}))
        item.setFillSymbol(QgsFillSymbol.createSimple({'color':spec['color'],'outline_style':'no'}))


def apply_legend_style(item,spec):
    size=spec.get('font_size',item.styleFont(QgsLegendStyle.SymbolLabel).pointSizeF())
    for component,points in [(QgsLegendStyle.Title,size+2),(QgsLegendStyle.SymbolLabel,size),(QgsLegendStyle.Subgroup,size)]:
        item.setStyleFont(component,font(points,spec.get('font_family'),spec.get('font_weight',400)))
    item.setColumnCount(int(spec.get('legend_columns',item.columnCount())))
    if 'color' in spec:item.setFontColor(QColor(spec['color']))


def apply_north_style(item,spec,folder,main):
    style=spec.get('north_style',STYLE_CONFIG.get('north_style','arrow'))
    color=spec.get('north_color',spec.get('color',STYLE_CONFIG.get('north_color','#263b43')))
    svg=folder/(item.id()+'-north.svg');svg.write_text(north_svg(style,color))
    item.setPicturePath(str(svg));item.setLinkedMap(main);item.setNorthMode(QgsLayoutItemPicture.TrueNorth)


def labels(layer,key,size=8,line=False):
    settings=QgsPalLayerSettings();settings.fieldName=key
    if line:
        settings.isExpression=True;settings.fieldName='CASE WHEN "ELEV" % 1000 = 0 THEN format_number("ELEV",0) END'
        settings.placement=Qgis.LabelPlacement.Line
    fmt=QgsTextFormat();fmt.setFont(font(size));fmt.setSize(size);fmt.setColor(QColor(INK))
    buffer=QgsTextBufferSettings();buffer.setEnabled(True);buffer.setSize(.6);buffer.setColor(QColor('#fffefa'))
    fmt.setBuffer(buffer);settings.setFormat(fmt)
    layer.setLabeling(QgsVectorLayerSimpleLabeling(settings));layer.setLabelsEnabled(True)


def vector_symbol(layer,color):
    if layer.geometryType()==Qgis.GeometryType.Polygon:
        return QgsFillSymbol.createSimple({'color':color,'outline_color':'#fffefa','outline_width':'.18'})
    if layer.geometryType()==Qgis.GeometryType.Line:
        return QgsLineSymbol.createSimple({'line_color':color,'line_width':'.28'})
    return QgsMarkerSymbol.createSimple({'color':color,'outline_color':'white','size':'2.0'})


def vector_style(layer,meta,breaks=None):
    style=meta.get('style',{});field=style.get('field');color=style.get('color','#467e74')
    index=layer.fields().indexFromName(field) if field else -1
    numeric=index>=0 and layer.fields()[index].isNumeric()
    if breaks and not numeric:raise ValueError('固定分级断点需绑定已有数值字段：'+layer.name())
    if meta.get('qml') and not breaks:
        layer.loadNamedStyle(meta['qml'])
    elif index>=0 and not breaks and (style.get('classification')=='categorical' or not numeric):
        unique=layer.uniqueValues(index)
        values=sorted((x for x in unique if not QgsVariantUtils.isNull(x)),key=str)
        categories=[QgsRendererCategory(value,vector_symbol(layer,CATEGORIES[i]),str(value)) for i,value in enumerate(values[:len(CATEGORIES)])]
        if len(values)>len(CATEGORIES) or len(values)!=len(unique):
            categories.append(QgsRendererCategory(None,vector_symbol(layer,'#a4afb3'),'其他 / 无值' if len(values)>len(CATEGORIES) else '无值'))
        layer.setRenderer(QgsCategorizedSymbolRenderer(field,categories))
    elif numeric:
        if breaks:
            lo,hi=layer.minimumValue(index),layer.maximumValue(index)
            if layer.featureCount() and (not QgsVariantUtils.isNull(lo) and lo<breaks[0] or not QgsVariantUtils.isNull(hi) and hi>breaks[-1]):
                raise ValueError('固定断点未覆盖图层字段范围：'+layer.name())
            palette=['#f1f3de','#dce8cb','#b6d1bb','#8db3a4','#63938a','#406e66','#265047']
            ranges=[]
            for i,(lower,upper) in enumerate(zip(breaks,breaks[1:])):
                shade=palette[round(i*6/max(1,len(breaks)-2))]
                ranges.append(QgsRendererRange(lower,upper,vector_symbol(layer,shade),f'{lower:g} – {upper:g}'))
            renderer=QgsGraduatedSymbolRenderer(field,ranges)
        else:
            renderer=QgsGraduatedSymbolRenderer();renderer.setClassAttribute(field)
            renderer.setClassificationMethod(QgsClassificationQuantile());renderer.updateClasses(layer,5)
        renderer.setLabelFormat(QgsRendererRangeLabelFormat('%1 - %2',0))
        if not breaks:
            for i,r in enumerate(renderer.ranges()):
                renderer.updateRangeSymbol(i,vector_symbol(layer,COLORS[min(i,4)]))
                renderer.updateRangeLabel(i,f'{r.lowerValue():g} – {r.upperValue():g}')
        layer.setRenderer(renderer)
    else:
        layer.setRenderer(QgsSingleSymbolRenderer(vector_symbol(layer,color)))
    layer.setOpacity(float(style.get('opacity',1)))
    key=next((x for x in ('name','NAME','Name') if x in layer.fields().names()),None)
    if key and style.get('labels',False):labels(layer,key)


def raster_style(layer,meta):
    stats=layer.dataProvider().bandStatistics(1,QgsRasterBandStats.All,layer.extent(),1000000)
    lo,hi=stats.minimumValue,stats.maximumValue
    if not math.isfinite(lo) or not math.isfinite(hi):raise ValueError('栅格缺少有效数值。')
    if hi<=lo:hi=lo+1
    ramp=QgsColorRampShader(lo,hi);ramp.setColorRampType(QgsColorRampShader.Interpolated)
    colors=TERRAIN_PALETTES[STYLE_CONFIG.get('terrain_palette','terrain')]['colors']
    if STYLE_CONFIG.get('terrain_reverse'):colors=list(reversed(colors))
    precision=STYLE_CONFIG.get('legend_precision',0)
    ramp.setColorRampItemList([QgsColorRampShader.ColorRampItem(lo+(hi-lo)*i/(len(colors)-1),QColor(c),f'{lo+(hi-lo)*i/(len(colors)-1):.{precision}f}') for i,c in enumerate(colors)])
    legend_settings=QgsColorRampLegendNodeSettings();numeric=QgsBasicNumericFormat();numeric.setNumberDecimalPlaces(precision)
    legend_settings.setNumericFormat(numeric);legend_settings.setMinimumLabel(f'{lo:,.{precision}f}');legend_settings.setMaximumLabel(f'{hi:,.{precision}f}')
    ramp.setLegendSettings(legend_settings)
    shader=QgsRasterShader(lo,hi);shader.setRasterShaderFunction(ramp)
    renderer=QgsSingleBandPseudoColorRenderer(layer.dataProvider(),1,shader)
    renderer.setClassificationMin(lo);renderer.setClassificationMax(hi);layer.setRenderer(renderer)
    return lo,hi


def add_label(layout,id,text,x,y,w,h,size=9,color=INK):
    item=QgsLayoutItemLabel(layout);item.setId(id);item.setText(text);item.setFont(font(size));item.setFontColor(QColor(color))
    layout.addLayoutItem(item);item.attemptMove(QgsLayoutPoint(x,y));item.attemptResize(QgsLayoutSize(w,h))
    return item


def position(value,width=10,height=20):
    return {'top-left':(7,7),'top-right':(100-width-7,7),'bottom-left':(7,100-height-7),'bottom-right':(100-width-7,100-height-7)}.get(value,(7,7))


def execute(request):
    global STYLE_CONFIG
    import processing
    job=Path(request['job']);out=job/'outputs';out.mkdir(exist_ok=True)
    project=QgsProject.instance();project.clear()
    for path in ['/System/Library/Fonts/Supplemental/Arial Unicode.ttf']:
        if Path(path).exists():QFontDatabase.addApplicationFont(path)
    if request['operation']=='open_project':
        if not project.read(request['path']):raise ValueError('QGIS 无法重新打开工程。')
        reverse={v:k for k,v in json.loads(project.customVariables().get('geoagent_layer_map','{}')).items()}
        outputs=[];metadata=[]
        for layer in project.layerTreeRoot().layerOrder():
            if layer.id() not in reverse:continue
            if not layer.isValid():raise ValueError('工程图层失效：'+layer.name())
            path=Path(layer.source().split('|')[0]).resolve()
            if not path.is_relative_to(job):raise ValueError('工程引用了包外数据。')
            if isinstance(layer,QgsVectorLayer) or isinstance(layer,QgsRasterLayer):
                style=out/(layer.id()+'.qml');layer.saveNamedStyle(str(style))
                outputs.append({'name':layer.name(),'path':str(path),'allow_file_only':True})
                metadata.append({'backend_id':reverse.get(layer.id(),layer.id()),'style_path':str(style),
                                 'visible':project.layerTreeRoot().findLayer(layer.id()).isVisible()})
        return {'outputs':outputs,'layer_metadata':metadata,'qgis_version':Qgis.QGIS_VERSION}
    config=request['layout'];STYLE_CONFIG=config
    operation=request['operation']
    legacy_request='page_mm' not in request
    save_project=operation in ('project','template') or request.get('include_project',legacy_request)
    folder=out/'project';data=folder/'data';styles=folder/'styles'
    if save_project:data.mkdir(parents=True,exist_ok=True);styles.mkdir(exist_ok=True)
    else:folder.mkdir(exist_ok=True)
    loaded={};original={};bindings={}
    map_ids=request.get('map_layers',[])
    if legacy_request and config.get('focus_layer_id'):
        map_ids=[config['focus_layer_id']]
    comparison_id=config.get('comparison_layer_id')
    for meta in request.get('layers',[]):
        source=Path(meta['path']);target=source
        if save_project:
            target=data/source.name;shutil.copy2(source,target)
        layer=QgsRasterLayer(str(target),meta['name']) if meta.get('kind')=='raster' else QgsVectorLayer(str(target),meta['name'],'ogr')
        if not layer.isValid():raise ValueError('QGIS 图层失效：'+meta['name'])
        if isinstance(layer,QgsVectorLayer):
            vector_style(layer,meta,config.get('class_breaks') if meta['id'] in map_ids[:1] or meta['id']==comparison_id else None)
        project.addMapLayer(layer);loaded[meta['id']]=layer;original[meta['id']]=meta;bindings[meta['id']]=layer.id()
    # QGIS inserts new tree nodes at the top; restore the workspace's explicit stack.
    root=project.layerTreeRoot()
    for meta in request.get('layers',[]):
        node=root.findLayer(loaded[meta['id']].id());clone=node.clone()
        root.removeChildNode(node);root.addChildNode(clone)
        clone.setItemVisibilityChecked(meta['style'].get('visible',True))
    focus_id=config.get('focus_layer_id')
    candidates=[loaded[x] for x in map_ids if x in loaded]
    if not candidates:raise ValueError('请先选择有效的制图图层。')
    focus=candidates[0]
    crs=QgsCoordinateReferenceSystem(config.get('map_crs') or focus.crs().authid() or 'EPSG:3857')
    if not crs.isValid():raise ValueError('无效出图投影。')
    project.setCrs(crs);project.setEllipsoid('WGS84')
    main_layers=candidates.copy()
    if config.get('template')=='terrain':
        if not isinstance(focus,QgsRasterLayer) or focus.bandCount()!=1:raise ValueError('地形模板需要单波段 DEM。')
        raster_style(focus,original.get(focus_id,{}))
        shade=QgsRasterLayer(focus.source(),'Hillshade')
        shade.setRenderer(QgsHillshadeRenderer(shade.dataProvider(),1,315,45));shade.setBlendMode(QPainter.CompositionMode_Multiply);shade.setOpacity(.4)
        shade.setCustomProperty('gaia/legend_exempt_reason','地形阴影仅用于明暗塑形，无独立定量图例。')
        project.addMapLayer(shade)
        contour_path=(data if save_project else folder)/'contours.gpkg'
        processing.run('gdal:contour',{'INPUT':focus.source(),'BAND':1,'INTERVAL':float(config.get('contour_interval',200)),
              'FIELD_NAME':'ELEV','CREATE_3D':False,'IGNORE_NODATA':False,'OFFSET':0,'OUTPUT':str(contour_path)})
        contour=QgsVectorLayer(str(contour_path),f"等高线 · {float(config.get('contour_interval',200)):g} m",'ogr')
        if not contour.isValid():raise ValueError('QGIS 等高线生成失败。')
        contour.setRenderer(QgsSingleSymbolRenderer(QgsLineSymbol.createSimple({'line_color':'91,85,66,150','line_width':'.10'})))
        labels(contour,'ELEV',7,True);project.addMapLayer(contour)
        main_layers=([contour] if config.get('terrain_contours',True) else [])+([shade] if config.get('terrain_hillshade',True) else [])+[focus]
    layout=QgsPrintLayout(project);layout.initializeDefaults();layout.setName(config.get('title','Map'))
    page=layout.pageCollection().pages()[0]
    if legacy_request:
        page.setPageSize(config.get('paper','A4'),
                         QgsLayoutItemPage.Portrait if config.get('orientation')=='portrait' else QgsLayoutItemPage.Landscape)
    else:
        page.setPageSize(QgsLayoutSize(*request['page_mm']))
    width,height=page.pageSize().width(),page.pageSize().height()
    sx,sy=width/297,height/210
    compact=config.get('paper')=='custom';summary=config.get('summary_text','')
    comparison=loaded.get(comparison_id)
    if comparison and config.get('template')!='standard':raise ValueError('双图对照使用通用地图模板。')
    if comparison and config.get('context_layer_id'):raise ValueError('双图对照需要使用位置插图占用的版面，请先关闭插图。')
    if config.get('class_breaks') and any(isinstance(x,QgsRasterLayer) for x in [focus,comparison]):
        raise ValueError('固定分级断点需要矢量图层的数值属性。')
    margin=max(4,min(15,width*.05));small=width<120
    title_size=11 if small else 16 if compact and width<220 else 20
    text_size=7 if small else 8 if compact else 9
    header=margin+(16 if small else 23)+(6 if summary else 0)
    footer=margin+(10 if small else 13)
    has_inset=bool(config.get('context_layer_id'))
    outside=config.get('legend_position')=='outside-right' and config.get('legend',True)
    reserve_bottom=config.get('legend',True) and (bool(comparison) or compact and small and outside)
    main=QgsLayoutItemMap(layout);main.setId('main_map');layout.addLayoutItem(main)
    if compact or comparison or summary:
        reserved=width*.26 if outside and not reserve_bottom or has_inset else 0
        body_width=width-2*margin-reserved
        map_width=(body_width-6)/2 if comparison else body_width
        map_height=height-header-footer-(21 if reserve_bottom else 0)
        if map_height<15:raise ValueError('纸张高度不足，请增大图幅或隐藏摘要/图例。')
        main.attemptMove(QgsLayoutPoint(margin,header));main.attemptResize(QgsLayoutSize(map_width,map_height))
    else:
        main.attemptMove(QgsLayoutPoint((32 if config.get('template')=='terrain' else 15)*sx,43*sy))
        main.attemptResize(QgsLayoutSize((150 if config.get('template')=='terrain' else 202)*sx,145*sy))
    main.setCrs(crs);main.setLayers(main_layers);main.setKeepLayerSet(True)
    extent=QgsRectangle()
    for layer in candidates+([comparison] if comparison else []):
        rectangle=QgsCoordinateTransform(layer.crs(),crs,project).transformBoundingBox(layer.extent())
        extent.combineExtentWith(rectangle)
    if config.get('extent'):
        extent=QgsCoordinateTransform(QgsCoordinateReferenceSystem(4326),crs,project).transformBoundingBox(QgsRectangle(*config['extent']))
    elif extent.isEmpty():
        center=extent.center()
        half=.001 if crs.isGeographic() else 60
        extent=QgsRectangle(center.x()-max(half,extent.width()/2),center.y()-max(half,extent.height()/2),
                            center.x()+max(half,extent.width()/2),center.y()+max(half,extent.height()/2))
    extent.scale(1.04);main.zoomToExtent(extent);main.setFrameEnabled(True);main.setFrameStrokeColor(QColor('#b5c4c7'))
    main.setBackgroundColor(QColor('#f3f6f5' if compact else '#e5edf1'))
    if compact or comparison or summary:
        line=7 if small else 11
        add_label(layout,'title',config.get('title','地图'),margin,margin,width-2*margin,line,title_size)
        add_label(layout,'subtitle',config.get('subtitle',''),margin,margin+line,width-2*margin,5,text_size,'#526871')
        if summary:add_label(layout,'summary',summary,margin,margin+line+6,width-2*margin,7,text_size,'#37565b')
        add_label(layout,'source',config.get('source_note',''),margin,height-footer+2,width-2*margin,8,7,'#526871')
    else:
        add_label(layout,'title',config.get('title','地图'),14*sx,12*sy,269*sx,14*sy,20)
        add_label(layout,'subtitle',config.get('subtitle',''),14*sx,28*sy,269*sx,10*sy,9,'#64757c')
        add_label(layout,'source',config.get('source_note',''),14*sx,194*sy,269*sx,12*sy,7,'#64757c')
    second=None
    if comparison:
        second=QgsLayoutItemMap(layout);second.setId('comparison_map');layout.addLayoutItem(second)
        second.attemptMove(QgsLayoutPoint(margin+map_width+6,header));second.attemptResize(QgsLayoutSize(map_width,map_height))
        second.setCrs(crs);second.setLayers([comparison]);second.setKeepLayerSet(True);second.zoomToExtent(extent)
        second.setFrameEnabled(True);second.setFrameStrokeColor(QColor('#b5c4c7'));second.setBackgroundColor(main.backgroundColor())
    def make_legend(id,map_item,map_layers):
        primary=map_layers[0]
        legend=QgsLayoutItemLegend(layout);legend.setId(id)
        legend.setTitle((config.get('legend_title') if id=='legend' else None) or primary.name())
        legend.setLinkedMap(map_item);legend.setAutoUpdateModel(False);legend.model().rootGroup().clear()
        for layer in map_layers:
            if not layer.customProperty('gaia/legend_exempt_reason',''):legend.model().rootGroup().addLayer(layer)
        if len(map_layers)==1:QgsLegendRenderer.setNodeLegendStyle(legend.model().rootGroup().findLayer(primary.id()),QgsLegendStyle.Hidden)
        if config.get('template')=='terrain':
            node=legend.model().rootGroup().findLayer(focus.id())
            QgsLegendRenderer.setNodeLegendStyle(node,QgsLegendStyle.Hidden)
            QgsMapLayerLegendUtils.setLegendNodeUserLabel(node,0,'海拔')
            for i,entry in enumerate(legend.model().layerLegendNodes(node)):
                if isinstance(entry,QgsColorRampLegendNode):QgsMapLayerLegendUtils.setLegendNodeSymbolSize(node,i,QSizeF(5,22))
            legend.model().refreshLayerLegend(node)
        legend_size=7 if small else 8
        legend.setStyleFont(QgsLegendStyle.Title,font(legend_size+2));legend.setStyleFont(QgsLegendStyle.SymbolLabel,font(legend_size));legend.setStyleFont(QgsLegendStyle.Subgroup,font(legend_size))
        if compact:
            legend.setBoxSpace(1);legend.setSymbolHeight(2.4)
            legend.setStyleMargin(QgsLegendStyle.Title,QgsLegendStyle.Bottom,1)
            legend.setStyleMargin(QgsLegendStyle.Symbol,QgsLegendStyle.Top,.8)
            legend.setStyleMargin(QgsLegendStyle.SymbolLabel,QgsLegendStyle.Top,.8)
        layout.addLayoutItem(legend)
        return legend
    if config.get('legend',True):
        legend=make_legend('legend',main,main_layers) if len(main_layers)==1 else make_legend('legend',main,[focus]+[x for x in main_layers if x!=focus])
        if reserve_bottom:
            legend.attemptMove(QgsLayoutPoint(margin,header+map_height+1))
            if small and len(main_layers)==1:
                legend.setColumnCount(2);legend.setSplitLayer(True)
            if second:
                other=make_legend('comparison_legend',second,[comparison])
                other.attemptMove(QgsLayoutPoint(second.pos().x(),header+map_height+1))
        elif outside:
            legend.attemptMove(QgsLayoutPoint(main.pos().x()+main.sizeWithUnits().width()+3,main.pos().y()+2))
        else:
            px,py=position(config.get('legend_position','bottom-right'),28,32)
            legend.attemptMove(QgsLayoutPoint(main.pos().x()+main.sizeWithUnits().width()*px/100,main.pos().y()+main.sizeWithUnits().height()*py/100))
    if config.get('north_arrow',True):
        svg=folder/'north.svg';svg.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="30" height="70" viewBox="0 0 30 70"><text x="15" y="13" text-anchor="middle" font-size="13" font-family="Arial">N</text><path d="M15 20 L5 44 L13 40 L13 66 L17 66 L17 40 L25 44Z" fill="#263b43"/></svg>')
        arrow=QgsLayoutItemPicture(layout);arrow.setId('north_arrow');layout.addLayoutItem(arrow)
        arrow.attemptResize(QgsLayoutSize(max(5,8*sx),max(11,19*sy)));arrow.setPicturePath(str(svg));arrow.setLinkedMap(main);arrow.setNorthMode(QgsLayoutItemPicture.TrueNorth)
        px,py=position(config.get('north_position','top-right'),8,20)
        arrow.attemptMove(QgsLayoutPoint(main.pos().x()+main.sizeWithUnits().width()*px/100,main.pos().y()+main.sizeWithUnits().height()*py/100))
    if config.get('scale_bar',True):
        scale=QgsLayoutItemScaleBar(layout);scale.setId('scale_bar');scale.setStyle('Single Box');scale.setLinkedMap(main);scale.applyDefaultSize()
        scale.setUnits(Qgis.DistanceUnit.Kilometers);scale.setUnitLabel('km');scale.setNumberOfSegments(2);scale.setNumberOfSegmentsLeft(0);scale.setFont(font(7))
        if compact:scale.setHeight(1.4);scale.setBoxContentSpace(.8)
        measure=QgsDistanceArea();measure.setSourceCrs(crs,project.transformContext());measure.setEllipsoid('WGS84')
        visible_extent=main.extent();center=visible_extent.center()
        ground_width=measure.measureLine(QgsPointXY(visible_extent.xMinimum(),center.y()),QgsPointXY(visible_extent.xMaximum(),center.y()))
        km=max(ground_width/1000*.10,.000001);power=10**math.floor(math.log10(km));segment=max(x*power for x in [1,2,5] if x*power<=km)
        scale.setUnitsPerSegment(segment);layout.addLayoutItem(scale)
        px,py=position(config.get('scale_position','bottom-left'),25,10)
        scale.attemptMove(QgsLayoutPoint(main.pos().x()+main.sizeWithUnits().width()*px/100,main.pos().y()+main.sizeWithUnits().height()*py/100))
    if config.get('grid',False):
        grid=main.grid();grid.setEnabled(True);grid.setCrs(QgsCoordinateReferenceSystem(4326))
        geo=QgsCoordinateTransform(crs,QgsCoordinateReferenceSystem(4326),project).transformBoundingBox(extent)
        grid.setIntervalX(.1 if geo.width()<1 else 2);grid.setIntervalY(.1 if geo.height()<1 else 1)
        grid.setAnnotationEnabled(True);grid.setAnnotationFormat(QgsLayoutItemMapGrid.DecimalWithSuffix);grid.setAnnotationPrecision(1);grid.setAnnotationFont(font(7))
        grid.setLineSymbol(QgsLineSymbol.createSimple({'line_color':'130,150,155,80','line_width':'.08'}))
        grid.setAnnotationFontColor(QColor('#64757c'))
        grid.setAnnotationDisplay(QgsLayoutItemMapGrid.LongitudeOnly,QgsLayoutItemMapGrid.Bottom)
        grid.setAnnotationDisplay(QgsLayoutItemMapGrid.LatitudeOnly,QgsLayoutItemMapGrid.Left)
        grid.setAnnotationDisplay(QgsLayoutItemMapGrid.HideAll,QgsLayoutItemMapGrid.Top)
        grid.setAnnotationDisplay(QgsLayoutItemMapGrid.HideAll,QgsLayoutItemMapGrid.Right)
    context_id=config.get('context_layer_id')
    if context_id in loaded:
        inset=QgsLayoutItemMap(layout);inset.setId('overview_map');layout.addLayoutItem(inset);inset.setCrs(QgsCoordinateReferenceSystem(4326))
        context=loaded[context_id].clone();context.setName('Overview context');context.setLabelsEnabled(False)
        context.setRenderer(QgsSingleSymbolRenderer(QgsFillSymbol.createSimple({'color':'#e7ede7','outline_color':'#a7b7af','outline_width':'.10'})))
        project.addMapLayer(context)
        inset.setLayers([context]);inset.setKeepLayerSet(True);inset.attemptMove(QgsLayoutPoint(228*sx,143*sy));inset.attemptResize(QgsLayoutSize(52*sx,37*sy))
        context_extent=QgsCoordinateTransform(context.crs(),inset.crs(),project).transformBoundingBox(context.extent());context_extent.scale(1.12);inset.zoomToExtent(context_extent)
        overview=inset.overviews().addOverview(QgsLayoutItemMapOverview('AOI',inset));inset.overviews().overview(0).setLinkedMap(main)
        add_label(layout,'overview_title','区域位置',228*sx,134*sy,52*sx,8*sy,8)
    items={x.id():x for x in layout.items() if isinstance(x,QgsLayoutItem) and x.id()}
    if request.get('template'):
        document=QDomDocument();document.setContent(Path(request['template']['path']).read_text())
        xml=document.toString()
        for backend_id,old_id in request['template'].get('bindings',{}).items():
            if backend_id in bindings:xml=xml.replace(old_id,bindings[backend_id])
        document.setContent(xml);rw=QgsReadWriteContext();rw.setPathResolver(QgsPathResolver(str(Path(request['template']['path']).parent/'project.qgz')))
        layout.loadFromTemplate(document,rw,True)
        layout.pageCollection().pages()[0].setPageSize(QgsLayoutSize(width,height))
        items={x.id():x for x in layout.items() if isinstance(x,QgsLayoutItem) and x.id()}
        if isinstance(items.get('main_map'),QgsLayoutItemMap):items['main_map'].setLayers(main_layers)
    specifications={id:{} for id in items};specifications.update(config.get('items',{}))
    for id,spec in specifications.items():
        item=items.get(id)
        if not item:
            if spec.get('kind')=='label':item=add_label(layout,id,spec.get('text','文本'),10,10,50,10,10)
            elif spec.get('kind')=='shape':
                item=QgsLayoutItemShape(layout);item.setId(id);layout.addLayoutItem(item)
            elif spec.get('kind')=='map':
                item=QgsLayoutItemMap(layout);item.setId(id);layout.addLayoutItem(item);item.setCrs(crs)
                item.setLayers(main_layers);item.setKeepLayerSet(True);item.zoomToExtent(extent)
            elif spec.get('kind')=='legend':
                item=QgsLayoutItemLegend(layout);item.setId(id);layout.addLayoutItem(item)
                item.setLinkedMap(main);item.setTitle(spec.get('title',config.get('legend_title') or '图例'))
                item.setAutoUpdateModel(False);item.model().rootGroup().clear();item.model().rootGroup().addLayer(focus)
            elif spec.get('kind')=='scale':
                item=QgsLayoutItemScaleBar(layout);item.setId(id);layout.addLayoutItem(item)
                item.setLinkedMap(main);item.setStyle('Single Box');item.applyDefaultSize();item.setFont(font(7))
            elif spec.get('kind')=='picture':
                item=QgsLayoutItemPicture(layout);item.setId(id);layout.addLayoutItem(item)
                if spec.get('picture_path'):
                    picture=Path(spec['picture_path']);assets=folder/'assets';assets.mkdir(exist_ok=True)
                    target=assets/picture.name;shutil.copy2(picture,target);item.setPicturePath(str(target))
                else:
                    svg=folder/'north.svg'
                    if not svg.exists():svg.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="30" height="70"><text x="15" y="14" text-anchor="middle">N</text><path d="M15 20L5 42L13 38L13 65L17 65L17 38L25 42Z"/></svg>')
                    item.setPicturePath(str(svg));item.setLinkedMap(main);item.setNorthMode(QgsLayoutItemPicture.TrueNorth)
            else:continue
            items[id]=item
        if isinstance(item,QgsLayoutItemPicture) and (id=='north_arrow' or spec.get('north') or spec.get('kind')=='picture') and not spec.get('picture_path'):
            apply_north_style(item,spec,folder,main)
        if isinstance(item,QgsLayoutItemScaleBar):apply_scale_style(item,spec)
        if isinstance(item,QgsLayoutItemLegend):apply_legend_style(item,spec)
        if 'x' in spec or 'y' in spec:item.attemptMove(QgsLayoutPoint(float(spec.get('x',item.pos().x())),float(spec.get('y',item.pos().y()))))
        if 'width' in spec or 'height' in spec:
            if isinstance(item,QgsLayoutItemLegend):item.setResizeToContents(False)
            item.attemptResize(QgsLayoutSize(float(spec.get('width',item.sizeWithUnits().width())),float(spec.get('height',item.sizeWithUnits().height()))))
        if 'rotation' in spec:item.setItemRotation(float(spec['rotation']))
        if 'visible' in spec:item.setVisibility(bool(spec['visible']))
        if 'locked' in spec:item.setLocked(bool(spec['locked']))
        if 'z' in spec:item.setZValue(float(spec['z']))
        if isinstance(item,QgsLayoutItemMap):
            if spec.get('layer_ids'):item.setLayers([loaded[x] for x in spec['layer_ids'] if x in loaded])
            if spec.get('map_extent'):item.zoomToExtent(QgsRectangle(*spec['map_extent']))
        if isinstance(item,QgsLayoutItemLegend) and 'title' in spec:item.setTitle(spec['title'])
        if isinstance(item,QgsLayoutItemShape):
            item.setSymbol(QgsFillSymbol.createSimple({'color':spec.get('fill','#ffffff'),'outline_color':spec.get('color',INK),'outline_width':'.25'}))
        if isinstance(item,QgsLayoutItemLabel):
            if 'text' in spec:item.setText(spec['text'])
            item.setFont(font(spec.get('font_size',item.font().pointSizeF()),spec.get('font_family'),spec.get('font_weight',600 if id=='title' else 400),spec.get('italic',False)))
            if 'color' in spec:item.setFontColor(QColor(spec['color']))
    layout.refresh()
    # Native legends and scale bars calculate their final bounds during the first paint.
    QgsLayoutExporter(layout).renderPageToImage(0,QSize(),40)
    if not request.get('template'):
        for id,key,default in [('north_arrow','north_position','top-right'),('scale_bar','scale_position','bottom-left'),
                               ('legend','legend_position','bottom-right')]:
            item=items.get(id);corner=config.get(key,default);spec=specifications.get(id,{})
            if not item or 'x' in spec or 'y' in spec or corner=='outside-right' or (id=='legend' and reserve_bottom):continue
            rect=main.rect();size=item.sizeWithUnits()
            gap=2.5
            x=rect.width()-size.width()-gap if corner.endswith('right') else gap
            y=rect.height()-size.height()-gap if corner.startswith('bottom') else gap
            item.attemptMove(QgsLayoutPoint(main.pos().x()+max(gap,x),main.pos().y()+max(gap,y)))
    answer={'bindings':bindings,'qgis_version':Qgis.QGIS_VERSION}
    if save_project:
        project.layoutManager().addLayout(layout)
        project.setFilePathStorage(Qgis.FilePathType.Relative)
        project.setCustomVariables({'geoagent_layer_map':json.dumps(bindings),'geoagent_layout':json.dumps(config)})
        project.viewSettings().setDefaultViewExtent(QgsReferencedRectangle(extent,crs))
        for backend_id,layer in loaded.items():layer.saveNamedStyle(str(styles/(backend_id+'.qml')))
        project_path=folder/'project.qgz';project.setFileName(str(project_path))
        if not project.write():raise ValueError('QGIS 工程保存失败：'+project.error())
        template=folder/'layout.qpt';layout.saveAsTemplate(str(template),QgsReadWriteContext())
        bundle=out/'qgis-project.zip'
        with zipfile.ZipFile(bundle,'w',zipfile.ZIP_DEFLATED) as archive:
            for path in folder.rglob('*'):
                if path.is_file():archive.write(path,str(path.relative_to(folder)))
        answer.update(project=str(project_path),template=str(template),bundle=str(bundle))
    if operation=='project' and not legacy_request:return answer
    exporter=QgsLayoutExporter(layout)
    if operation=='render':
        renders=[]
        for fmt in request.get('formats') or [request.get('format','pdf')]:
            rendered=render_file(exporter,out,fmt,request.get('dpi',150))
            if request.get('audit',legacy_request):
                from qgis_audit import capture
                rendered['audit']=capture(layout,items,exporter,out,request.get('dpi',150),preview=legacy_request or fmt=='svg')
            renders.append(rendered)
        if 'formats' in request:answer['renders']=renders
        else:answer.update(renders[0])
        if not legacy_request:return answer
    scene=[]
    page=layout.pageCollection().pages()[0]
    page.setVisibility(False)
    visible={id:item.isVisible() for id,item in items.items()}
    for item in items.values():item.setVisibility(False)
    tiles=out/'elements';tiles.mkdir(exist_ok=True)
    for id,item in items.items():
        item.setVisibility(True)
        rotation=item.itemRotation();item.setItemRotation(0)
        rect=item.sceneBoundingRect();image=exporter.renderRegionToImage(rect,QSize(),130)
        target=tiles/(id+'.png');image.save(str(target),'PNG');item.setVisibility(False)
        kind='map' if isinstance(item,QgsLayoutItemMap) else 'label' if isinstance(item,QgsLayoutItemLabel) else 'legend' if isinstance(item,QgsLayoutItemLegend) else 'scale' if isinstance(item,QgsLayoutItemScaleBar) else 'picture' if isinstance(item,QgsLayoutItemPicture) else 'shape'
        entry={'id':id,'kind':kind,'label':id,'x':item.pos().x(),'y':item.pos().y(),'width':item.sizeWithUnits().width(),'height':item.sizeWithUnits().height(),
               'rotation':rotation,'z':item.zValue(),'visible':visible[id],'locked':item.isLocked(),'image_path':str(target)}
        item.setItemRotation(rotation)
        if kind in ('label','scale','legend'):
            qfont=item.font() if kind!='legend' else item.styleFont(QgsLegendStyle.SymbolLabel)
            weight=int(getattr(qfont.weight(),'value',qfont.weight()))
            entry.update(font_family=qfont.family(),font_size=qfont.pointSizeF(),font_weight=weight if weight>99 else 700 if weight>=75 else 600 if weight>=63 else 500 if weight>=57 else 400)
        if kind=='label':entry.update(text=item.text(),color=item.fontColor().name(),italic=item.font().italic())
        if kind=='scale':entry.update(scale_style=item.style(),scale_units=item.unitLabel(),scale_segments=item.numberOfSegments(),color=item.fontColor().name(),scale_ground_segment_m=item.unitsPerSegment()*(1000 if item.units()==Qgis.DistanceUnit.Kilometers else 1))
        if kind=='legend':entry.update(title=item.title(),legend_columns=item.columnCount(),color=item.fontColor().name())
        if kind=='picture' and (id=='north_arrow' or config.get('items',{}).get(id,{}).get('north')):
            spec=config.get('items',{}).get(id,{})
            entry.update(north=True,north_style=spec.get('north_style',config.get('north_style','arrow')),north_color=spec.get('north_color',spec.get('color',config.get('north_color','#263b43'))))
        if kind=='map':
            e=item.extent();entry.update(map_extent=[e.xMinimum(),e.yMinimum(),e.xMaximum(),e.yMaximum()],map_crs=item.crs().authid())
        scene.append(entry)
    for id,item in items.items():item.setVisibility(visible[id])
    page.setVisibility(True)
    answer['scene']={'width':width,'height':height,'units':'mm','elements':scene}
    return answer


def render_file(exporter,out,fmt,dpi):
    suffix='jpg' if fmt=='jpeg' else fmt
    destination=out/('map.'+suffix)
    if fmt=='pdf':
        settings=QgsLayoutExporter.PdfExportSettings()
        settings.textRenderFormat=Qgis.TextRenderFormat.AlwaysText
        writer=exporter.exportToPdf
    elif fmt=='svg':
        settings=QgsLayoutExporter.SvgExportSettings()
        writer=exporter.exportToSvg
    else:
        settings=QgsLayoutExporter.ImageExportSettings()
        writer=exporter.exportToImage
    settings.dpi=dpi
    result=writer(str(destination),settings)
    if result!=QgsLayoutExporter.Success:raise ValueError(f'QGIS 导出 {fmt.upper()} 失败：{result}')
    return {'format':fmt,'rendered_path':str(destination)}
