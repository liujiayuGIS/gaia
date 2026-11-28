"""Physical page sizes shared by the editor and renderers."""

PROFILES={
    'paper-single':{'label':'论文单栏','width_mm':85,'height_mm':105,'output_dpi':300},
    'paper-double':{'label':'论文双栏','width_mm':180,'height_mm':125,'output_dpi':300},
    'slides':{'label':'16:9 汇报','width_mm':320,'height_mm':180,'output_dpi':150},
}


def page_size(spec):
    if spec.get('paper')=='custom':
        return spec['width_mm'],spec['height_mm']
    width,height={'A3':(420,297),'A4':(297,210)}[spec.get('paper','A4')]
    return (height,width) if spec.get('orientation')=='portrait' else (width,height)
