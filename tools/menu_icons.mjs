// 只使用原型 face() 的透明像素。PNG 和 ICNS 在构建前生成，应用运行时不依赖 Node。
import fs from 'node:fs';
import {crc32, deflateSync} from 'node:zlib';
import {execFileSync} from 'node:child_process';

function word(value) {
  const buf = Buffer.alloc(4);
  buf.writeUInt32BE(value);
  return buf;
}
function chunk(tag, payload) {
  const bytes = Buffer.concat([Buffer.from(tag), payload]);
  return Buffer.concat([word(payload.length), bytes, word(crc32(bytes))]);
}

function png(w, h, pixel) {
  const stride = w * 4 + 1;
  const data = Buffer.alloc(h * stride);
  for(let y=0;y<h;y++) for(let x=0;x<w;x++)
    data.writeUInt32BE(pixel(x,y), y*stride+1+4*x);
  return Buffer.concat([
    Buffer.from('89504e470d0a1a0a','hex'),
    chunk('IHDR',Buffer.concat([word(w),word(h),Buffer.from([8,6,0,0,0])])),
    chunk('IDAT',deflateSync(data,{level:9})),chunk('IEND',Buffer.alloc(0))
  ]);
}

export function icons(pixels, colors) {
  const dest = 'host/src/momodesk';
  const rgba = colors.map(hex => hex ?
    Number.parseInt((hex.length===4 ? hex.slice(1).replace(/./g,'$&$&') : hex.slice(1))+'ff',16) : 0);
  const cat = (x,y) => rgba[pixels[y*40+x]];
  fs.writeFileSync(dest+'/cat.png',png(40,32,cat));
  const folder = '.runtime/MomoDesk.iconset';
  fs.mkdirSync(folder,{recursive:true});
  for(const size of [16,32,128,256,512]) for(const scale of [1,2]) {
    const n=size*scale;
    const buf=png(n,n,(x,y)=>{
      const u=(x+.5)/n-.5, v=(y+.5)/n-.5;
      const r=Math.max(Math.abs(u)-.24,0)**2+Math.max(Math.abs(v)-.24,0)**2;
      if(r>.17**2) return 0;
      const a=Math.floor(u*56+20), b=Math.floor(v*56+16);
      if(a>=0 && a<40 && b>=0 && b<32 && cat(a,b)) return cat(a,b);
      return v<0 ? 0x302949ff : 0x28223fff;
    });
    fs.writeFileSync(folder+'/icon_'+size+'x'+size+(scale>1?'@2x':'')+'.png',buf);
  }
  execFileSync('/usr/bin/iconutil',['-c','icns',folder,'-o',dest+'/MomoDesk.icns']);
}
