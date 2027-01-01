/* Sales towers: a small WebGL stage without any library. It draws only while something moves (opening, a change, a drag);
   at rest it costs nothing. Without WebGL the same heights are drawn with plain HTML blocks. Names and numbers are HTML. */
const Stage=(()=>{
const PITCH=.24,CP=Math.cos(PITCH),SP=Math.sin(PITCH),F=1/Math.tan(.14);
let el,cv,box,gl,pr,U={},M={},tops={},cols=[],opt={},pick,t0=0,raf=0,ang=-.68,angFrom=-1.3,drag=null,moved=false,lay={},lastKey='';
const calm=matchMedia('(prefers-reduced-motion:reduce)');
const rgb=h=>[1,3,5].map(i=>Math.pow(parseInt(h.slice(i,i+2),16)/255,2.2));

/* ---- geometry: rounded boxes and quads, baked with colour + (metal, rough, glow) ---- */
const rbox=(o,[cx,cy,cz],[w,h,d],r,c,m)=>{const H=[w/2,h/2,d/2],ax=i=>r?[-H[i],-H[i]+r*.35,-H[i]+r,H[i]-r,H[i]-r*.35,H[i]]:[-H[i],H[i]];
 for(let a=0;a<3;a++)for(const s of[-1,1]){const b=(a+1)%3,e=(a+2)%3,B=ax(b),E=ax(e);
  const vt=(i,j)=>{const p=[];p[a]=s*H[a];p[b]=B[i];p[e]=E[j];let n=[0,0,0],q=p;
   if(r){const k=p.map((x,z)=>Math.max(-H[z]+r,Math.min(H[z]-r,x)));n=p.map((x,z)=>x-k[z]);const l=Math.hypot(...n);n=n.map(x=>x/l);q=k.map((x,z)=>x+n[z]*r)}else n[a]=s;
   return[q[0]+cx,q[1]+cy,q[2]+cz,...n,...c,...m]};
  for(let i=0;i<B.length-1;i++)for(let j=0;j<E.length-1;j++){const A=vt(i,j),C=vt(i+1,j),D=vt(i+1,j+1),G=vt(i,j+1);s>0?o.push(...A,...C,...D,...A,...D,...G):o.push(...A,...D,...C,...A,...G,...D)}}};
const quad=(o,p,c,m)=>{const u=p[1].map((x,i)=>x-p[0][i]),v=p[3].map((x,i)=>x-p[0][i]);let n=[u[1]*v[2]-u[2]*v[1],u[2]*v[0]-u[0]*v[2],u[0]*v[1]-u[1]*v[0]];const l=Math.hypot(...n);n=n.map(x=>x/l);
 for(const i of[0,1,2,0,2,3])o.push(...p[i],...n,...c,...m)};
const GOLD=rgb('#eab04a'),IV=rgb('#d9c4a0'),LIT=rgb('#ffb347'),WOOD=rgb('#4a2410'),STONE=rgb('#3a0a1a'),mG=[1,.25,0],mM=[0,.8,0],mL=[0,.6,.95];
/* the branch model: front (+z) and right (+x) are the sides that can be seen */
const shop=(c,fl)=>{const o=[],C=rgb(c),h=.44*fl+.12,b=.39;
 rbox(o,[0,.03,0],[1.1,.06,1.1],.02,rgb('#c9a873'),mM);rbox(o,[0,.06+h/2,0],[b*2,h,b*2],.015,IV,mM);
 const z=b+.004,face=(u,v,w,k,col,m)=>{quad(o,[[u,v,z],[u+w,v,z],[u+w,v+k,z],[u,v+k,z]],col,m);};
 const side=(u,v,w,k,col,m)=>quad(o,[[z,v,-u],[z,v,-u-w],[z,v+k,-u-w],[z,v+k,-u]],col,m);
 face(-.3,.06,.18,.29,WOOD,mM);face(-.06,.12,.36,.21,LIT,mL);side(-.3,.12,.6,.21,LIT,mL);
 for(let f=1;f<fl;f++)for(const u of[-.29,-.09,.11]){face(u,.06+.44*f+.14,.18,.22,LIT,mL);side(u,.06+.44*f+.14,.18,.22,LIT,mL)}
 for(let i=0;i<7;i++){const k=.88/7,a=-.44+i*k,cl=i%2?IV:C,y=.47,y2=.37,q=b+.2;
  quad(o,[[a,y2,q],[a+k,y2,q],[a+k,y,b],[a,y,b]],cl,mM);quad(o,[[q,y2,-a],[q,y2,-a-k],[b,y,-a-k],[b,y,-a]],cl,mM);
  quad(o,[[a,y2-.045,q],[a+k,y2-.045,q],[a+k,y2,q],[a,y2,q]],cl,mM);quad(o,[[q,y2-.045,-a],[q,y2-.045,-a-k],[q,y2,-a-k],[q,y2,-a]],cl,mM)}
 const t=.06+h;rbox(o,[0,t+.02,0],[.9,.045,.9],.012,GOLD,mG);rbox(o,[0,t+.075,0],[.84,.08,.84],.02,C,[0,.3,0]);
 rbox(o,[-.2,t+.22,-.18],[.15,.24,.15],.015,rgb('#8a5a3a'),mM);rbox(o,[-.2,t+.345,-.18],[.19,.035,.19],.01,GOLD,mG);
 return{o,h:t+.36}};
const build=()=>{
 let o=[];rbox(o,[0,.09,0],[1.5,.18,1.5],.04,STONE,[0,.25,0]);rbox(o,[0,.2,0],[1.4,.045,1.4],.018,GOLD,mG);M.base=mesh(o);
 o=[];rbox(o,[0,0,0],[1.2,1,1.2],.05,[1,1,1],[0,.15,0]);M.shaft=mesh(o);
 o=[];rbox(o,[0,.03,0],[1.3,.06,1.3],.02,GOLD,mG);M.cap=mesh(o);
 o=[];rbox(o,[0,.03,0],[1.3,.06,1.3],.02,GOLD,mG);for(const[x,z,X,Z]of[[-.5,.5,.5,.5],[.5,.5,.5,-.5],[.5,-.5,-.5,-.5],[-.5,-.5,-.5,.5]])quad(o,[[x,.06,z],[X,.06,Z],[X*.02,.34,Z*.02],[x*.02,.34,z*.02]],GOLD,[1,.3,0]);M.tip=mesh(o);
 o=[];for(const s of[-1,1]){rbox(o,[0,0,s*.73],[1.54,.075,.075],.03,rgb('#ffc44d'),[1,.14,.18]);rbox(o,[s*.73,0,0],[.075,.075,1.54],.03,rgb('#ffc44d'),[1,.14,.18])}M.ring=mesh(o);
 o=[];quad(o,[[-1,0,1],[1,0,1],[1,0,-1],[-1,0,-1]],[0,0,0],[0,0,0]);M.floor=mesh(o)};
const mesh=o=>{const b=gl.createBuffer();gl.bindBuffer(gl.ARRAY_BUFFER,b);gl.bufferData(gl.ARRAY_BUFFER,new Float32Array(o),gl.STATIC_DRAW);return{b,n:o.length/12}};
const topOf=c=>{const k=c.c+c.fl;if(!tops[k]){const s=shop(c.c,c.fl);tops[k]=Object.assign(gl?mesh(s.o):{},{h:s.h})}return tops[k]};

const VS=`precision highp float;attribute vec3 p,n,c,m;uniform vec3 T,A;uniform vec2 V;uniform float S,H,Y;varying vec3 N,W,C,Q,L;
void main(){vec3 q=p;q.y=H>0.?(p.y>0.?p.y-.5+H:p.y+.5):p.y;L=q;q*=S;float a=cos(A.x),b=sin(A.x);q=vec3(a*q.x+b*q.z,q.y,-b*q.x+a*q.z)+T;N=vec3(a*n.x+b*n.z,n.y,-b*n.x+a*n.z);W=q;C=c;Q=m;
q.y=q.y*Y-A.y;vec3 e=vec3(q.x,q.y*${CP.toFixed(4)}-q.z*${SP.toFixed(4)},q.y*${SP.toFixed(4)}+q.z*${CP.toFixed(4)}-A.z);
gl_Position=vec4(e.x*V.x,e.y*V.y,(-e.z-A.z)*.05*-e.z,-e.z);}`;
const FS=`precision highp float;varying vec3 N,W,C,Q,L;uniform vec3 B,T;uniform float H,O,D,G;
vec3 env(vec3 r,float k){float w=.06+k*.5;vec3 e=mix(vec3(.05,.008,.016),vec3(.34,.13,.13),smoothstep(-.4,1.,r.y));
e+=vec3(1.7,1.5,1.2)*smoothstep(.72-w,.72+w,dot(r,normalize(vec3(.25,1.,.5))));
e+=vec3(1.25,1.05,.85)*smoothstep(.2+w,.2-w,abs(r.x+.62))*smoothstep(.75+w,.5-w,abs(r.y-.12))*step(0.,r.z+.4);
e+=vec3(.7,.35,.2)*smoothstep(.12+w,.12-w,abs(r.x-.86))*smoothstep(.8,.2,abs(r.y));return e;}
void main(){if(G>.5){float d=length(L.xz);float a=G>1.5?.62*smoothstep(1.,.35,d):.8*smoothstep(1.,.5,d);gl_FragColor=vec4(G>1.5?vec3(0.):vec3(.105,.012,.04)*a,a);return;}
vec3 n=normalize(N),v=normalize(vec3(-(W.x-T.x)*1.7-W.x*.12,1.5+(1.4-W.y)*.55,4.2)),c=C*B;float me=Q.x,ro=Q.y;
if(H>0.){vec2 g=abs(n.y)>.5?vec2(9.):vec2(.6-min(abs(L.x),abs(L.z)),min(L.y,H-L.y));float d=min(g.x,g.y),w=.011+fwidth(d);float l=smoothstep(w,w*.4,abs(d-.14))*O;c=mix(c,vec3(.85,.52,.12),l);me=l;ro+=l*.1;c*=mix(.62,1.,smoothstep(0.,H*.7,L.y));}
vec3 r=reflect(-v,n);float df=max(dot(n,normalize(vec3(-.45,.85,.75))),0.);vec3 hemi=mix(vec3(.12,.05,.06),vec3(.4,.32,.3),n.y*.5+.5);
float f=.03+.4*pow(1.-max(dot(n,v),0.),4.);vec3 s=env(r,ro);
vec3 k=c*(hemi+df*vec3(1.3,1.12,.92))*(1.-me)+s*mix(vec3(f*(1.-ro*.7)*2.2),c*1.25,me)+c*Q.z+c*me*.12;
k=pow(1.-exp(-k*1.35*D),vec3(1./2.2));gl_FragColor=vec4(k,1.);}`;
const start=()=>{
 if(location.hash==='#flat')return;
 gl=cv.getContext('webgl',{antialias:true,alpha:true,premultipliedAlpha:true,powerPreference:'low-power'});if(!gl)return;
 gl.getExtension('OES_standard_derivatives');pr=gl.createProgram();
 for(const[t,s]of[[gl.VERTEX_SHADER,VS],[gl.FRAGMENT_SHADER,'#extension GL_OES_standard_derivatives:enable\n'+FS]]){const h=gl.createShader(t);gl.shaderSource(h,s);gl.compileShader(h);if(!gl.getShaderParameter(h,gl.COMPILE_STATUS)){console.error(gl.getShaderInfoLog(h));gl=null;return}gl.attachShader(pr,h)}
 ['p','n','c','m'].forEach((a,i)=>gl.bindAttribLocation(pr,i,a));gl.linkProgram(pr);if(!gl.getProgramParameter(pr,gl.LINK_STATUS)){gl=null;return}
 gl.useProgram(pr);for(const u of'TAVSHYBODG')U[u]=gl.getUniformLocation(pr,u);
 for(let i=0;i<4;i++)gl.enableVertexAttribArray(i);gl.enable(gl.BLEND);gl.blendFunc(gl.ONE,gl.ONE_MINUS_SRC_ALPHA);build();
 cv.addEventListener('webglcontextlost',()=>{gl=null;cv.hidden=true;tops={};layout();kick()},{once:true})};

/* ---- layout: every tower stands at the same depth, so heights stay comparable; all start from zero ---- */
const layout=()=>{const w=el.clientWidth,h=el.clientHeight,n=cols.length,many=opt.many,step=many?(n>7?1.55:1.85):2,bot=many?62:86,lab=many?30:44;
 const total=n*step+(many?.35:.25),ppw=Math.min(w/total,many?(w>600?62:58):h*.19),tops_=gl?Math.max(...cols.map(c=>c.fl?topOf(c).h+.06:.36)):.1;
 const maxH=(h-bot-lab)/ppw/CP-.22-tops_-.12,hi=Math.max(...cols.map(c=>Math.max(c.v,c.p||0)));
 lay={w,h,ppw,ty:(h/2-bot)/ppw/CP,dist:h*F/2/ppw,step,maxH,n};
 cols.forEach((c,i)=>{c.x=((n-1)/2-i)*step;c.H=c.v/hi*maxH;c.R=c.p?c.p/hi*maxH:0;     /* right to left: first on the right */
  c.b.style.cssText=`left:${w/2+c.x*ppw-step*ppw/2}px;width:${step*ppw}px`});
 el.style.setProperty('--vs',many?(ppw*step<46?'16px':'19px'):'32px');el.style.setProperty('--cs',many?'16px':'19px');
 const r=Math.min(devicePixelRatio||1,2);if(cv.width!==Math.round(w*r)||cv.height!==Math.round(h*r)){cv.width=Math.round(w*r);cv.height=Math.round(h*r)}};
const scr=y=>lay.h/2-(y-lay.ty)*CP*lay.ppw*lay.dist/(lay.dist-(y-lay.ty)*SP);

const draw=now=>{raf=0;const T=calm.matches?1e9:now-t0;let live=false,a=ang;
 if(angFrom!=null){const e=Math.min(1,T/1300);a=angFrom+(ang-angFrom)*(1-Math.pow(1-e,3));if(e<1)live=true;else angFrom=null}
 cols.forEach((c,i)=>{const e=Math.max(0,Math.min(1,(T-i*70)/850)),k=1-Math.pow(1-e,3);if(e<1)live=true;c.h=c.f+(c.H-c.f)*k;c.r=c.g+(c.R-c.g)*k;
  const y=.22+c.h+(gl?c.fl?topOf(c).h+.06:.36:.08),ry=c.R?.22+c.r+.06:0;c.l.style.transform=`translate(-50%,${Math.max(2,scr(Math.max(y,ry))-(opt.many?26:42))}px)`});
 if(gl){const{w,h,ppw,ty,dist}=lay;gl.viewport(0,0,cv.width,cv.height);gl.clearColor(0,0,0,0);gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);
  gl.uniform2f(U.V,F*h/w,F);
  const put=(m,x,y,s,H,b,dim,g)=>{gl.bindBuffer(gl.ARRAY_BUFFER,m.b);for(let i=0;i<4;i++)gl.vertexAttribPointer(i,3,gl.FLOAT,false,48,i*12);
   gl.uniform3f(U.T,x,y,0);gl.uniform1f(U.S,s);gl.uniform1f(U.H,H);gl.uniform3fv(U.B,b);gl.uniform1f(U.D,dim);gl.uniform1f(U.G,g||0);gl.drawArrays(gl.TRIANGLES,0,m.n)};
  const ONE=[1,1,1],all=y=>{gl.uniform1f(U.Y,y);gl.uniform3f(U.A,a,ty,dist);gl.uniform1f(U.O,1);
   for(const c of cols){const d=c.on?1:.5;put(M.base,c.x,0,1,0,ONE,d);if(c.h>.02)put(M.shaft,c.x,.22,1,Math.max(c.h,.11),c.k,d);put(c.fl?M.cap:M.tip,c.x,.22+c.h,1,0,ONE,d);
    if(c.fl)put(topOf(c),c.x,.28+c.h,1,0,ONE,d);if(c.r>.05)put(M.ring,c.x,.22+c.r,1,0,ONE,c.on?1.15:.6)}};
  gl.enable(gl.DEPTH_TEST);all(-1);
  gl.disable(gl.DEPTH_TEST);gl.uniform1f(U.Y,1);gl.uniform3f(U.A,0,ty,dist);put(M.floor,0,0,lay.n*lay.step*.56+.6,0,ONE,1,1);
  for(const c of cols)put(M.floor,c.x,0,1.5,0,ONE,1,2);
  gl.enable(gl.DEPTH_TEST);gl.clear(gl.DEPTH_BUFFER_BIT);all(1);
 }else cols.forEach(c=>{const y=scr(.22),W=lay.ppw*1.2,x=lay.step*lay.ppw/2;
  c.q=c.q||c.b.insertBefore(Object.assign(document.createElement('i'),{className:'flat'}),c.l);c.o=c.o||c.b.insertBefore(Object.assign(document.createElement('i'),{className:'ring'}),c.l);
  const s=y-scr(.22+c.h);c.q.style.cssText=`left:${x}px;top:${y-s}px;height:${s}px;width:${W}px;background-color:${c.c};opacity:${c.on?1:.5}`;c.o.style.cssText=`left:${x}px;width:${W*1.25}px;top:${scr(.22+c.r)-2}px;${c.R?'':'display:none'}`});
 if(live)kick()};
const kick=()=>{if(!raf)raf=requestAnimationFrame(draw)};

return{
 init(e,fn){el=e;pick=fn;cv=el.querySelector('canvas');box=el.querySelector('#cols');start();if(!gl)cv.hidden=true;
  el.addEventListener('pointerdown',e=>{drag={x:e.clientX,a:ang};moved=false});
  addEventListener('pointermove',e=>{if(!drag)return;const d=e.clientX-drag.x;if(Math.abs(d)>8)moved=true;if(moved){angFrom=null;ang=Math.max(-1.35,Math.min(-.22,drag.a+d*.008));kick()}});
  for(const t of['pointerup','pointercancel'])addEventListener(t,()=>drag=null);
  box.addEventListener('click',e=>{const b=e.target.closest('.col');if(b&&!moved)pick(b.dataset.id);moved=false});
  const ro=new ResizeObserver(()=>{if(cols.length){layout();kick()}});ro.observe(el)},
 show(list,o){const same=o.key===lastKey,morph=!same&&!o.many&&!opt.many&&cols.length===list.length,old=cols;
  const focus=document.activeElement&&document.activeElement.dataset.id;opt=o;lastKey=o.key;el.classList.toggle('many',o.many);
  box.innerHTML=list.map(c=>`<button class="col" data-id="${c.id}" aria-label="${c.al}"${o.many?` aria-pressed="${!!c.sel}"`:''}><span class="v">${c.t}</span><span class="c"><b>${c.name}</b>${c.sub||''}</span></button>`).join('');
  cols=list.map((c,i)=>{const b=box.children[i];return Object.assign(c,{b,l:b.firstChild,k:rgb(c.c),f:same||morph?old[i].h:0,g:same||morph?old[i].r:0})});
  layout();if(!same){t0=performance.now();if(!morph)angFrom=ang-.7}else{t0=-1e6}
  if(focus!=null&&same){const b=[...box.children].find(x=>x.dataset.id===focus);b&&b.focus({preventScroll:true})}
  kick()}
}})();
