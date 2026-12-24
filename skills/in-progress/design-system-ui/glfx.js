/* GLSL-Hintergründe (WebGL 1). window.GlFx = {names, start(canvas,name,rgb), snippet(name,rgb)} */
(function () {
  'use strict';
  var HEAD = 'precision mediump float;uniform vec2 r;uniform float t;uniform vec3 c;' +
    'float h(vec2 p){return fract(sin(dot(p,vec2(12.9898,78.233)))*43758.5453);}' +
    'void main(){vec2 uv=(gl_FragCoord.xy*2.-r)/r.y;float v=0.;';
  var TAIL = 'v=clamp(v,0.,1.);gl_FragColor=vec4(c*v,v);}';   /* durchsichtig, wo nichts leuchtet */
  var BODY = {
    matrix: 'vec2 g=gl_FragCoord.xy/14.;float col=floor(g.x);float y=fract(g.y/28.+t*(.08+h(vec2(col,1.))*.25)+h(vec2(col,2.)));' +
      'v=pow(1.-y,4.)*step(.45,h(floor(g)+floor(t*3.)))*.8;',
    tunnel: 'float d=length(uv);float a=atan(uv.y,uv.x);v=smoothstep(.85,1.,sin(.9/max(d,.05)*4.+t*3.)*cos(a*8.))*d*.7;',
    grid: 'if(uv.y<-.05){float z=.4/-uv.y;vec2 p=vec2(uv.x*z,z+t*.6)*4.;vec2 l=abs(fract(p)-.5);v=smoothstep(.42,.5,max(l.x,l.y))*min(1.,-uv.y*1.6);}',
    particles: 'for(int i=0;i<30;i++){float f=float(i);vec2 p=vec2(h(vec2(f,3.))*4.-2.,fract(h(vec2(f,4.))+t*.04*(1.+h(vec2(f,5.))))*2.2-1.1);' +
      'v+=.0025/max(length(uv-p),.004);}v=min(v,1.)*.8;'
  };
  function shader(name) { return HEAD + BODY[name] + TAIL; }

  /* eigenständig, ohne Außenbezug: wird auch als Text in gebaute Seiten eingesetzt */
  function mount(canvas, frag, rgb) {
    var gl = canvas.getContext('webgl');
    if (!gl) return null;
    function sh(type, src) { var s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s); gl.attachShader(prg, s); }
    var prg = gl.createProgram();
    sh(gl.VERTEX_SHADER, 'attribute vec2 p;void main(){gl_Position=vec4(p,0.,1.);}');
    sh(gl.FRAGMENT_SHADER, frag);
    gl.linkProgram(prg);
    if (!gl.getProgramParameter(prg, gl.LINK_STATUS)) return null;
    gl.useProgram(prg);
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
    var p = gl.getAttribLocation(prg, 'p');
    gl.enableVertexAttribArray(p);
    gl.vertexAttribPointer(p, 2, gl.FLOAT, false, 0, 0);
    var ur = gl.getUniformLocation(prg, 'r'), ut = gl.getUniformLocation(prg, 't');
    gl.uniform3fv(gl.getUniformLocation(prg, 'c'), rgb);
    var still = window.matchMedia('(prefers-reduced-motion: reduce)').matches, id = 0;
    function draw(ms) {
      var w = canvas.clientWidth, h = canvas.clientHeight;
      if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
      gl.viewport(0, 0, w, h);
      gl.uniform2f(ur, w, h);
      gl.uniform1f(ut, still ? 3 : ms / 1000);
      gl.drawArrays(gl.TRIANGLES, 0, 3);
      if (!still) id = requestAnimationFrame(draw);
    }
    id = requestAnimationFrame(draw);
    return function () { cancelAnimationFrame(id); };
  }

  window.GlFx = {
    names: Object.keys(BODY),
    start: function (canvas, name, rgb) { return BODY[name] ? mount(canvas, shader(name), rgb) : null; },
    snippet: function (name, rgb) {
      if (!BODY[name]) return '';
      return '<canvas id="dkzfx" aria-hidden="true" style="position:fixed;inset:0;width:100%;height:100%;' +
        'z-index:-1;pointer-events:none;opacity:.55"></canvas><script>(' + mount.toString() +
        ')(document.getElementById("dkzfx"),' + JSON.stringify(shader(name)) + ',' + JSON.stringify(rgb) + ');<\/script>';
    }
  };
})();
