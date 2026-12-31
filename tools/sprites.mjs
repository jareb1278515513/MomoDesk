// 从用户的原型采样 80×80 逻辑像素。透明像素保留屏幕渐变底色。
import fs from 'node:fs';
import vm from 'node:vm';
import {gzipSync} from 'node:zlib';

const html = fs.readFileSync('MOMO.html','utf8');
const scripts = [...html.matchAll(/<script>([^]*?)<\/script>/g)];
const api = vm.runInNewContext(scripts.slice(0,2).map(m=>m[1]).join('\n')+
  ';({scene,neon,face})', {}, {timeout:1000});
const accents = ['#54f6a2','#54f6a2','#ffcf52','#ff686d','#8cb6ff','#b5b8cd','#ffa45a','#b5b8cd'];
const colors = [null];
function canvas(w,h) {
  let matrix = [0,0,1,1];
  const stack = [], pixels = new Uint8Array(w*h);
  return {
    pixels,
    save(){stack.push([...matrix])}, restore(){matrix=stack.pop()},
    translate(x,y){matrix[0]+=x*matrix[2];matrix[1]+=y*matrix[3]},
    scale(x,y){matrix[2]*=x;matrix[3]*=y},
    clearRect(){pixels.fill(0)},
    fillRect(x,y,a,b) {
      const [tx,ty,sx,sy]=matrix;
      const color = this.fillStyle.toLowerCase();
      if (!colors.includes(color)) colors.push(color);
      const idx=colors.indexOf(color);
      const left=Math.round(tx+sx*(sx<0?x+a:x));
      const right=Math.round(tx+sx*(sx<0?x:x+a));
      for(let j=Math.round(ty+sy*y);j<Math.round(ty+sy*(y+b));j++)
        if(j>=0 && j<h) pixels.fill(idx,j*w+Math.max(0,left),j*w+Math.min(w,right));
    }
  };
}

if (process.argv.includes('--menu-icons')) {
  const ctx=canvas(40,32);
  ctx.translate(2,2);
  api.face(ctx,0,0);
  const {icons}=await import('./menu_icons.mjs');
  icons(ctx.pixels,colors);
  process.exit(0);
}

const frames = [], index = [], offsets = [];
let bytes = 0;
function pack(pixels) {
  const runs=[];
  for(let i=0;i<pixels.length;){
    let n=1;
    while(n<255 && pixels[i+n]===pixels[i]) n++;
    runs.push(n,pixels[i]);i+=n;
  }
  offsets.push(bytes);
  bytes+=runs.length;
  frames.push(runs);
}
for (const draw of [api.scene,api.neon]) {
  for (let m=0;m<8;m++) {
    const count=m<6?60:1;
    index.push(frames.length);
    for(let i=0;i<count;i++){
      const ctx=canvas(80,80);
      ctx.scale(1/3,1/3);
      draw(ctx,m<6?m:0,i/12,accents[m]);
      if(m>=6){
        // 新增静止停止符和未知短横线，去掉工作中的气泡或光条。
        if(draw===api.scene){
          for(let y=18;y<34;y++)ctx.pixels.fill(0,y*80+54,y*80+71);
        }else{
          ctx.pixels.fill(0,47*80,59*80);
        }
        ctx.fillStyle=accents[m];
        ctx.fillRect(58*3,(m===6?21:24)*3,24,m===6?24:6);
      }
      pack(ctx.pixels);
    }
  }
}
offsets.push(bytes);
if(colors.length>255) throw Error('调色板溢出');
const rgb=colors.map(hex=>{
  if(!hex)return 0;
  const v=parseInt(hex.length===4?hex.slice(1).replace(/./g,'$&'):hex.slice(1),16);
  return ((v>>8)&0xf800)|((v>>5)&0x7e0)|((v>>3)&31);
});
const out='static const uint16_t palette[]={'+rgb+'};\n'+
  'static const uint16_t firstFrame[]={'+index+'};\n'+
  'static const uint32_t offsets[]={'+offsets+'};\n'+
  'static const uint8_t runs[]={\n'+frames.join(',\n')+'};\n';
fs.writeFileSync('firmware/assets/sprites.h.gz',gzipSync(out,{level:9}));
console.log(frames.length,'frames',bytes,'bytes',colors.length,'colors');
