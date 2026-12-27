# Encode a local image for the S9 list panel. Windows PowerShell or pwsh, no network.
param(
    [Parameter(Mandatory=$true)][string]$Image,
    [Parameter(Mandatory=$true)][string]$OutputFile,
    [ValidateSet('Color','Relief')][string]$Style='Color',
    [ValidateSet(2,3,4)][int]$Scale=3,
    [ValidateRange(0,10000)][int]$Penalty=480
)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing
if (-not ('NovaMenuEncoder' -as [type])) {
Add-Type -TypeDefinition @'
using System;
using System.Collections.Generic;

public static class NovaMenuEncoder {
    // Input is BGR24. Crop to 3:2 around the centre while keeping square pixels.
    static int Clip(int v,int n) { return Math.Min(n-1,Math.Max(0,v)); }
    static int RGB(int r,int g,int b) { return (Clip(r,256)<<16)|(Clip(g,256)<<8)|Clip(b,256); }
    static int Diff(int a,int b) {
        int r=(a>>16)-(b>>16),g=(a>>8&255)-(b>>8&255),v=(a&255)-(b&255);
        return r*r+2*g*g+v*v;
    }
    static int Nearest(int[] p,int c) {
        int k=0,d=Int32.MaxValue;
        for(int i=0;i<p.Length;i++) { int e=Diff(p[i],c); if(e<d){ d=e;k=i; } }
        return k;
    }
    static int[] Quantize(int[] src,byte[] ids) {
        int[] palette={0x060609,0x0d0c15,0x15121d,0x211b28,0x2b2632,0x34303c,0x423a46,
            0x4e4654,0x644652,0x755660,0x523338,0x3e292f,0x55172d,0x731734,0x8a2334,0x331225};
        for(int pass=0;pass<9;pass++) {
            long[,] bins=new long[16,4];
            for(int i=0;i<src.Length;i++) {
                int c=src[i], j=Nearest(palette,c);
                ids[i]=(byte)j;
                bins[j,0]+=c>>16; bins[j,1]+=c>>8&255; bins[j,2]+=c&255; bins[j,3]++;
            }
            if(pass<8)for(int j=0;j<16;j++){
                long n=bins[j,3];
                if(n>0)palette[j]=RGB((int)((bins[j,0]+n/2)/n),(int)((bins[j,1]+n/2)/n),(int)((bins[j,2]+n/2)/n));
            }
        }
        return palette;
    }
    // Optimal row segmentation for the one/two-byte run format. Suppress
    // near-identical short runs first. No additional work on the camera.
    static void Optimize(int[] src,byte[] ids,int[] pal,int w,int h,int penalty){
        int[] cost=new int[w+1],length=new int[w+1],color=new int[w+1];
        for(int y=0;y<h;y++){
            int start=y*w;
            for(int x=1;x<=w;x++){
                cost[x]=Int32.MaxValue;
                for(int k=0;k<16;k++){
                    int loss=penalty;
                    for(int n=1;n<=Math.Min(x,271);n++){
                        if(n==16)loss+=penalty;
                        loss+=Diff(pal[k],src[start+x-n]);
                        if(loss>=cost[x])break;
                        int candidate=cost[x-n]+loss;
                        if(candidate<cost[x]){cost[x]=candidate;length[x]=n;color[x]=k;}
                    }
                }
            }
            for(int x=w;x>0;x-=length[x])
                for(int i=1;i<=length[x];i++)ids[start+x-i]=(byte)color[x];
        }
    }
    public static byte[] Pack(byte[] pixels,int iw,int ih,int stride,int s,bool relief,int penalty) {
        int w=552/s,h=432/s;
        int[] src=new int[w*h],lum=new int[w*h];
        double step=Math.Min(iw/(double)w,ih/(double)h);
        double ox=(iw-w*step)/2, oy=(ih-h*step)/2;
        for(int y=0;y<h;y++)for(int x=0;x<w;x++){
            int r=0,g=0,b=0;
            for(int j=0;j<4;j++)for(int k=0;k<4;k++){
                int u=Clip((int)(ox+(x+(k+0.5)/4)*step),iw);
                int v=Clip((int)(oy+(y+(j+0.5)/4)*step),ih);
                int pos=v*stride+u*3;
                b+=pixels[pos];g+=pixels[pos+1];r+=pixels[pos+2];
            }
            r/=16;g/=16;b/=16;
            int i=y*w+x;
            lum[i]=(r+2*g+b)/4;
            // Keep the labels, values and header legible over light artwork.
            double fade=Math.Min(1.0,Math.Min((x*s+22)/202.0,((w-x)*s+32)/118.0));
            fade*=Math.Min(1.0,Math.Min((y*s+6)/68.0,((h-y)*s+18)/80.0));
            int red=Math.Max(0,r-g-28);
            src[i]=RGB(Math.Min(160,5+(int)(fade*(r*.37+red*.49))),5+(int)(fade*g*.31),
                       10+(int)(fade*(b*.35+red*.06)));
        }
        byte[] ids=new byte[w*h];
        int[] palette;
        if(!relief){
            palette=Quantize(src,ids);
            if(penalty>0)Optimize(src,ids,palette,w,h,penalty);
        }
        else {
            palette=new int[16];
            for(int k=0;k<16;k++){
                int v=k<7?2+k*3:23+(k-7)*10;
                palette[k]=RGB(v,v*9/10,v+5+k/2);
            }
            for(int y=0;y<h;y++)for(int x=0;x<w;x++){
                int i=y*w+x;
                int v=lum[i]-(lum[Clip(y-1,h)*w+Clip(x-1,w)]+lum[Clip(y+1,h)*w+Clip(x+1,w)])/2;
                int a=Math.Abs(v);
                ids[i]=(byte)(a<28?7:v<0?2:13);
            }
        }
        // 0..11 magic, payload checksum, scale. 12..75 ARGB palette.
        // 76..111 start offsets of the 18 independent 24-row bands.
        List<byte> file=new List<byte>(new byte[112]);
        file[0]=78;file[1]=66;file[2]=71;file[3]=49;file[8]=(byte)s;
        for(int k=0;k<16;k++)for(int j=0;j<4;j++)
            file[12+k*4+j]=(byte)((0xff000000u | (uint)palette[k])>>(j*8));
        for(int y=0;y<h;y++){
            if(y*s%24==0){
                int p=76+y*s/24*2;
                file[p]=(byte)file.Count; file[p+1]=(byte)(file.Count>>8);
            }
            for(int x=0;x<w;){
                int j=x+1;
                while(j<w && j-x<271 && ids[y*w+x]==ids[y*w+j])j++;
                int n=j-x;
                file.Add((byte)((Math.Min(n-1,15)<<4)|ids[y*w+x]));
                if(n>=16)file.Add((byte)(n-16));
                x=j;
            }
        }
        uint sum=2166136261u;
        for(int j=8;j<file.Count;j++)sum=unchecked((sum^file[j])*16777619u);
        for(int j=0;j<4;j++)file[4+j]=(byte)(sum>>(j*8));
        return file.ToArray();
    }
}
'@
}
$bitmap = [System.Drawing.Bitmap]::new((Resolve-Path -LiteralPath $Image).Path)
try {
    $rect = [System.Drawing.Rectangle]::new(0,0,$bitmap.Width,$bitmap.Height)
    $data = $bitmap.LockBits($rect,[System.Drawing.Imaging.ImageLockMode]::ReadOnly,[System.Drawing.Imaging.PixelFormat]::Format24bppRgb)
    try {
        if ($data.Stride -le 0) { throw "Unsupported image stride" }
        $raw = [byte[]]::new($data.Stride*$data.Height)
        [System.Runtime.InteropServices.Marshal]::Copy($data.Scan0,$raw,0,$raw.Length)
        $bytes = [NovaMenuEncoder]::Pack($raw,$data.Width,$data.Height,$data.Stride,$Scale,($Style -eq 'Relief'),$Penalty)
    } finally { $bitmap.UnlockBits($data) }
} finally { $bitmap.Dispose() }
$dest = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($OutputFile)
if ($dest -eq (Resolve-Path -LiteralPath $Image).Path) { throw "Choose a separate output file" }
if ($bytes.Length -gt 8448) { throw "Encoded size $($bytes.Length) B exceeds 8448 B. Use a larger scale or Relief." }
[System.IO.File]::WriteAllBytes($dest,$bytes)
Write-Output ("{0} {1}x{2} {3} B" -f $Style,(552/$Scale),(432/$Scale),$bytes.Length)
