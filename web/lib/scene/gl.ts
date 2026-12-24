/** Compile and link a program. Throws with the driver's message: the page then does without.
 * `recorded`: what lib/flight/picture.ts should be able to read back from the vertex shader. */
export function link(gl: WebGL2RenderingContext, vertex: string, fragment: string, recorded: string[] = []): WebGLProgram {
  const program = gl.createProgram()!;
  for (const [type, source] of [[gl.VERTEX_SHADER, vertex], [gl.FRAGMENT_SHADER, fragment]] as const) {
    const shader = gl.createShader(type)!;
    gl.shaderSource(shader, source);
    gl.compileShader(shader);
    if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(shader) ?? "shader");
    gl.attachShader(program, shader);
  }
  if (recorded.length) gl.transformFeedbackVaryings(program, recorded, gl.INTERLEAVED_ATTRIBS);
  gl.linkProgram(program);
  if (recorded.length && !gl.getProgramParameter(program, gl.LINK_STATUS)) return link(gl, vertex, fragment); // better a scene that can't be recorded than none
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(program) ?? "link");
  return program;
}
