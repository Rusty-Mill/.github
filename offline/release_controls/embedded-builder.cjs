const {createHash} = require("node:crypto");
function encode(value) {
  if (value === null || typeof value === "boolean" || typeof value === "string")
    return JSON.stringify(value);
  if (Number.isSafeInteger(value)) return JSON.stringify(value);
  if (Array.isArray(value)) return "[" + value.map(encode).join(",") + "]";
  if (typeof value !== "object" || Object.getPrototypeOf(value) !== Object.prototype)
    throw Error("unsupported snapshot type");
  return "{" + Object.keys(value).sort().map(k => JSON.stringify(k) + ":" + encode(value[k])).join(",") + "}";
}
function digest(value) { return createHash("sha256").update(encode(value)).digest("hex"); }
function releaseBody(a, current, definition, proposed) {
  const fields = ["before","cluster","definition","service","taskDefinition"];
  if (encode(Object.keys(a).sort()) !== encode(fields) ||
      fields.some(k => typeof a[k] !== "string" || !a[k])) throw Error("approval shape");
  if (current.enableExecuteCommand !== false || current.serviceArn !== a.service ||
      current.clusterArn !== a.cluster || definition.taskDefinitionArn !== a.taskDefinition)
    throw Error("identity or Exec state");
  if (digest(current) !== a.before || digest(definition) !== a.definition) throw Error("snapshot mismatch");
  const exact = {cluster:a.cluster, service:a.service, taskDefinition:a.taskDefinition, enableExecuteCommand:false};
  if (encode(proposed) !== encode(exact)) throw Error("unapproved update body");
  return encode(exact);
}
module.exports = {encode,digest,releaseBody};
