package cn.laap.lite

import java.io.BufferedReader
import java.io.InputStreamReader
import java.io.OutputStreamWriter
import java.net.InetSocketAddress
import java.net.Socket
import org.json.JSONObject

class LaapSocket(
    private val host: String,
    private val port: Int,
    private val token: String,
) : AutoCloseable {
    private var socket: Socket? = null
    private var reader: BufferedReader? = null
    private var writer: OutputStreamWriter? = null

    @Synchronized
    fun connect() {
        if (socket != null) return
        val next = Socket()
        next.connect(InetSocketAddress(host, port), 3000)
        next.soTimeout = 5000
        socket = next
        reader = BufferedReader(InputStreamReader(next.getInputStream(), Charsets.UTF_8))
        writer = OutputStreamWriter(next.getOutputStream(), Charsets.UTF_8)
    }

    @Synchronized
    fun call(payload: JSONObject): JSONObject {
        connect()
        payload.put("auth", token)
        writer!!.write(payload.toString())
        writer!!.write("\n")
        writer!!.flush()
        val line = reader!!.readLine() ?: throw IllegalStateException("连接已关闭")
        return JSONObject(line)
    }

    @Synchronized
    override fun close() {
        runCatching { socket?.close() }
        socket = null
        reader = null
        writer = null
    }
}
