// Ambient types for static image imports (Metro resolves these to an asset id).
declare module '*.png' {
  const asset: number;
  export default asset;
}
declare module '*.jpg' {
  const asset: number;
  export default asset;
}
