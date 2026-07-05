# CPU 使用率过高排查指南

## 问题现象

服务器 CPU 使用率持续超过 90%，系统响应变慢，用户访问超时。

## 排查步骤

### 1. 定位高 CPU 进程

```bash
# 查看 CPU 占用最高的进程
top -o %CPU -n 1 | head -20

# 或使用 htop（更直观）
htop
```

记录 CPU 占用最高的前 3 个进程 PID 和进程名。

### 2. 分析进程的线程 CPU 分布

```bash
# 查看特定进程的线程列表
top -H -p <PID>

# 使用 perf 采样 CPU 热点
perf top -p <PID>
```

### 3. 检查 JVM 应用（如 Java 服务）

```bash
# 获取 Java 进程的线程 dump
jstack <PID> > thread_dump.txt

# 查看 GC 情况
jstat -gcutil <PID> 1000 10
```

常见原因：频繁 Full GC、死循环、锁竞争。

### 4. 检查系统级原因

```bash
# 查看上下文切换频率
vmstat 1 10

# 查看中断分布
cat /proc/interrupts

# 检查是否有大量僵尸进程
ps aux | grep 'Z'
```

### 5. 临时缓解措施

- 如果确认是应用层问题，先扩容或重启服务
- 调整进程 CPU 限制：`cpulimit -p <PID> -l 50`
- 对于 Java 应用，可临时调大 GC 线程数

## 常见根因汇总

| 类别 | 常见原因 | 排查方向 |
|------|---------|---------|
| 应用代码 | 死循环、递归过深 | 线程 dump + 火焰图 |
| GC 问题 | 内存泄漏导致频繁 Full GC | jstat + heap dump |
| 配置不当 | 线程池过大 | 检查线程数配置 |
| 外部攻击 | CC 攻击、挖矿病毒 | 检查网络流量和陌生进程 |
