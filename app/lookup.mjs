import {getMovieDetail,getMovieMagnets} from './dist/javbus-parser.js'
const code=process.argv[2]
try {
 const d=await getMovieDetail(code)
 if(!d.gid || !d.uc || !d.title) throw Error('No verified detail')
 const rows=await getMovieMagnets({movieId:code,gid:d.gid,uc:d.uc})
 console.log(JSON.stringify({title:d.title,actors:d.stars.map(x=>x.name),rows:rows.map(({id,title,isHD,hasSubtitle,size,numberSize,shareDate})=>({id,title,isHD,hasSubtitle,size,numberSize,shareDate}))}))
} catch(e) {
 console.error(e.response?.statusCode || e.code || 'No verified detail')
 process.exitCode=1
}
