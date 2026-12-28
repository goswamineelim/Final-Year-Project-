/*
 * One flight of the drone cell in ns-3 with 5G-LENA, to check the Python simulator.
 *
 * Positions, line of sight, shadowing, file sizes and arrival times come from Python
 * (ns3/compare.py export). ns-3 supplies the rest: 3GPP path loss and fast fading, CSI-RS
 * reports, link adaptation, HARQ and the protocol stack.
 */

#include "endurance-scheduler.h"

#include "ns3/antenna-module.h"
#include "ns3/applications-module.h"
#include "ns3/core-module.h"
#include "ns3/internet-module.h"
#include "ns3/mobility-module.h"
#include "ns3/network-module.h"
#include "ns3/nr-module.h"

#include <algorithm>
#include <array>
#include <cmath>
#include <fstream>
#include <iomanip>
#include <map>
#include <sstream>
#include <string>
#include <vector>

using namespace ns3;

NS_LOG_COMPONENT_DEFINE("UavCell");

namespace
{

constexpr uint16_t PORT = 1234;
constexpr uint32_t PACKET_BYTES = 1400;
const Time REPAIR_PERIOD = MilliSeconds(100); // longer than any HARQ delay
const Time PROBE_AFTER = Seconds(1);

struct User
{
    double distance; //!< metres on the ground
    bool los;
    double shadowDb; //!< extra loss
    double arrival;  //!< seconds after take-off
    uint64_t size;   //!< bytes
    uint64_t received{0}; //!< bytes, each counted once
    double finish{-1};    //!< seconds after take-off, -1 if the drone left first

    // The app sends missing packets again. Every transmission has its own number and the path
    // keeps the order, so a number is lost once a later one has been in for REPAIR_PERIOD.
    Ptr<Socket> socket;
    std::vector<uint32_t> chunkOf;  //!< file chunk carried by each transmission
    std::vector<bool> hasChunk;     //!< chunks the phone holds
    std::vector<bool> arrived;      //!< transmissions that reached the phone
    uint32_t newest{0};             //!< one past the latest transmission that arrived
    uint32_t settled{0};            //!< value of newest one period ago
    uint32_t checked{0};            //!< transmissions before this one are dealt with
    Time lastArrival;
};

/// Line of sight decided by Python and fixed for the flight.
class FixedLosModel : public ChannelConditionModel
{
  public:
    static TypeId GetTypeId()
    {
        static TypeId tid = TypeId("ns3::FixedLosModel").SetParent<ChannelConditionModel>();
        return tid;
    }

    void Set(uint32_t node, bool los)
    {
        auto condition = CreateObject<ChannelCondition>();
        condition->SetLosCondition(los ? ChannelCondition::LOS : ChannelCondition::NLOS);
        condition->SetO2iCondition(ChannelCondition::O2O);
        m_conditions[node] = condition;
    }

    Ptr<ChannelCondition> GetChannelCondition(Ptr<const MobilityModel> a,
                                              Ptr<const MobilityModel> b) const override
    {
        // The drone is not in the map, so exactly one end of a drone-user link is found.
        auto it = m_conditions.find(a->GetObject<Node>()->GetId());
        return it != m_conditions.end() ? it->second
                                        : m_conditions.at(b->GetObject<Node>()->GetId());
    }

    int64_t AssignStreams(int64_t) override
    {
        return 0;
    }

  private:
    std::map<uint32_t, Ptr<ChannelCondition>> m_conditions;
};

std::vector<User>
ReadFlight(const std::string& path)
{
    std::ifstream in(path);
    NS_ABORT_MSG_IF(!in, "cannot read " << path);
    std::vector<User> users;
    std::string line;
    std::getline(in, line); // header
    while (std::getline(in, line))
    {
        std::replace(line.begin(), line.end(), ',', ' ');
        std::istringstream fields(line);
        uint32_t index;
        User u;
        fields >> index >> u.distance >> u.los >> u.shadowDb >> u.arrival >> u.size;
        NS_ABORT_MSG_IF(!fields, "bad line in " << path << ": " << line);
        users.push_back(u);
    }
    NS_ABORT_MSG_IF(users.empty(), "no users in " << path);
    return users;
}

uint32_t
ChunkBytes(const User* user, uint32_t chunk)
{
    return std::min<uint64_t>(PACKET_BYTES, user->size - uint64_t{chunk} * PACKET_BYTES);
}

void
SendChunk(User* user, uint32_t chunk)
{
    const auto number = static_cast<uint32_t>(user->chunkOf.size());
    user->chunkOf.push_back(chunk);
    user->arrived.push_back(false);
    std::array<uint8_t, PACKET_BYTES> data{};
    std::copy_n(reinterpret_cast<const uint8_t*>(&number), sizeof(number), data.begin());
    const auto bytes = std::max<uint32_t>(ChunkBytes(user, chunk), sizeof(number));
    user->socket->Send(Create<Packet>(data.data(), bytes));
}

/// Hand a whole file to the network. The short gap only avoids overflowing the wired queues.
void
SendFile(User* user, uint32_t chunk)
{
    SendChunk(user, chunk);
    if (chunk + 1 < user->hasChunk.size())
    {
        Simulator::Schedule(MicroSeconds(2), &SendFile, user, chunk + 1);
    }
}

/// Send lost packets again. The phone's request itself is not simulated.
void
Repair(User* user)
{
    if (user->finish >= 0)
    {
        return;
    }
    for (; user->checked < user->settled; ++user->checked)
    {
        const uint32_t chunk = user->chunkOf[user->checked];
        if (!user->arrived[user->checked] && !user->hasChunk[chunk])
        {
            SendChunk(user, chunk);
        }
    }
    user->settled = user->newest;
    // If the last packets are lost, nothing later shows it. One extra packet does.
    if (Simulator::Now() - user->lastArrival >= PROBE_AFTER)
    {
        user->lastArrival = Simulator::Now();
        const auto it = std::find(user->hasChunk.begin(), user->hasChunk.end(), false);
        SendChunk(user, std::distance(user->hasChunk.begin(), it));
    }
    Simulator::Schedule(REPAIR_PERIOD, &Repair, user);
}

void
StartDownload(User* user)
{
    user->hasChunk.assign((user->size + PACKET_BYTES - 1) / PACKET_BYTES, false);
    user->lastArrival = Simulator::Now();
    SendFile(user, 0);
    Simulator::Schedule(REPAIR_PERIOD, &Repair, user);
}

void
Received(User* user, Time takeOff, Ptr<const Packet> packet, const Address&)
{
    uint32_t number = UINT32_MAX;
    packet->CopyData(reinterpret_cast<uint8_t*>(&number), sizeof(number));
    NS_ABORT_MSG_IF(number >= user->chunkOf.size(), "unknown packet number " << number);
    user->lastArrival = Simulator::Now();
    user->arrived[number] = true;
    user->newest = std::max(user->newest, number + 1);
    const uint32_t chunk = user->chunkOf[number];
    if (user->hasChunk[chunk])
    {
        return;
    }
    user->hasChunk[chunk] = true;
    user->received += ChunkBytes(user, chunk);
    if (user->received == user->size)
    {
        user->finish = (Simulator::Now() - takeOff).GetSeconds();
    }
}

} // namespace

int
main(int argc, char* argv[])
{
    std::string flight;
    std::string scheduler = "PF";
    std::string out = "users.csv";
    double duration = 30;
    double power = 1420;
    uint32_t seed = 1;
    bool traces = false;

    CommandLine cmd(__FILE__);
    cmd.AddValue("flight", "CSV with one line per user, from ns3/compare.py", flight);
    cmd.AddValue("scheduler", "RR, MR, PF, SRPT or Endurance", scheduler);
    cmd.AddValue("out", "Result CSV", out);
    cmd.AddValue("duration", "Flight time the battery allows, in seconds", duration);
    cmd.AddValue("power", "Hover plus radio power, in watts", power);
    cmd.AddValue("seed", "Random run number, used for fading", seed);
    cmd.AddValue("traces", "Write the 5G-LENA trace files to the current folder", traces);
    cmd.Parse(argc, argv);

    RngSeedManager::SetRun(seed);
    auto users = ReadFlight(flight);
    const auto n = static_cast<uint32_t>(users.size());
    const Time takeOff = MilliSeconds(500); // time for the users to connect
    const Time landing = takeOff + Seconds(duration);

    Config::SetDefault("ns3::NrRlcUm::MaxTxBufferSize", UintegerValue(0)); // unlimited
    // RLC AM counts sent but unconfirmed data as waiting. After a file ends that can stay with
    // the scheduler, which then gives the finished user empty slots. HARQ still repairs errors.
    Config::SetDefault("ns3::NrGnbRrc::QosFlowToRlcMapping", EnumValue(NrGnbRrc::RLC_UM_ALWAYS));
    Config::SetDefault("ns3::ThreeGppChannelModel::UpdatePeriod", TimeValue(Seconds(0)));

    // Python has fixed distances. Here users walk slowly, which is what makes the fading change.
    NodeContainer gnb(1);
    NodeContainer ues(n);
    MobilityHelper mobility;
    mobility.SetMobilityModel("ns3::ConstantPositionMobilityModel");
    mobility.Install(gnb);
    gnb.Get(0)->GetObject<MobilityModel>()->SetPosition(Vector(0, 0, 100));
    mobility.SetMobilityModel("ns3::ConstantVelocityMobilityModel");
    mobility.Install(ues);
    auto angle = CreateObject<UniformRandomVariable>();
    auto los = CreateObject<FixedLosModel>();
    for (uint32_t i = 0; i < n; ++i)
    {
        const double at = angle->GetValue(0, 2 * M_PI);
        const double walk = at + M_PI / 2; // around the cell centre, so the distance stays
        auto m = ues.Get(i)->GetObject<ConstantVelocityMobilityModel>();
        m->SetPosition(
            Vector(users[i].distance * std::cos(at), users[i].distance * std::sin(at), 1.5));
        m->SetVelocity(Vector(0.83 * std::cos(walk), 0.83 * std::sin(walk), 0));
        los->Set(ues.Get(i)->GetId(), users[i].los);
    }

    auto epc = CreateObject<NrPointToPointEpcHelper>();
    auto nr = CreateObject<NrHelper>();
    nr->SetEpcHelper(epc); // no beamforming helper: every user shares one omnidirectional beam

    CcBwpCreator creator;
    CcBwpCreator::SimpleOperationBandConf bandConf(3.5e9, 40e6, 1);
    auto band = creator.CreateOperationBandContiguousCc(bandConf);
    auto channel = CreateObject<NrChannelHelper>();
    channel->ConfigureFactories("RMa", "Default", "ThreeGpp");
    channel->SetPathlossAttribute("ShadowingEnabled", BooleanValue(false)); // from Python, below
    channel->AssignChannelsToBands({band});
    auto bwps = CcBwpCreator::GetAllBwps({band});
    auto spectrum = bwps[0].get()->GetChannel();
    spectrum->GetPropagationLossModel()->SetAttribute("ChannelConditionModel", PointerValue(los));
    spectrum->GetPhasedArraySpectrumPropagationLossModel()
        ->GetObject<MatrixBasedChannelModel>()
        ->SetAttribute("ChannelConditionModel", PointerValue(los));

    // Without battery energy our scheduler protects nobody, which makes it channel-aware SRPT.
    const bool srpt = scheduler == "SRPT";
    const bool ours = srpt || scheduler == "Endurance";
    nr->SetSchedulerTypeId(
        TypeId::LookupByName("ns3::NrMacSchedulerOfdma" + (ours ? "Endurance" : scheduler)));
    if (ours)
    {
        nr->SetSchedulerAttribute("UsableEnergy", DoubleValue(srpt ? 0 : duration * power));
        nr->SetSchedulerAttribute("Power", DoubleValue(power));
        nr->SetSchedulerAttribute("TakeOff", TimeValue(takeOff));
    }
    nr->SetAttribute("NumRbPerRbg", UintegerValue(8));

    // Without CSI-RS only served users are measured, which would hide everyone who waits.
    nr->SetAttribute("CsiFeedbackFlags", UintegerValue(CQI_CSI_RS));
    nr->SetGnbPhyAttribute("CsiRsPeriodicity", UintegerValue(20));
    // One report per 16 resource blocks, a size the standard allows for 106 blocks (default 8).
    nr->SetPmSearchAttribute("SubbandSize", UintegerValue(16));

    nr->SetDlErrorModel("ns3::NrEesmIrT1"); // MCS table 1
    nr->SetUlErrorModel("ns3::NrEesmIrT1");
    nr->SetGnbDlAmcAttribute("AmcModel", EnumValue(NrAmc::ErrorModel));
    nr->SetGnbUlAmcAttribute("AmcModel", EnumValue(NrAmc::ErrorModel));
    for (bool isUe : {true, false})
    {
        auto set = [&](const std::string& name, const AttributeValue& value) {
            isUe ? nr->SetUeAntennaAttribute(name, value) : nr->SetGnbAntennaAttribute(name, value);
        };
        set("NumRows", UintegerValue(1));
        set("NumColumns", UintegerValue(1));
        set("AntennaElement", PointerValue(CreateObject<IsotropicAntennaModel>()));
    }

    auto gnbDev = nr->InstallGnbDevice(gnb, bwps);
    auto ueDevs = nr->InstallUeDevice(ues, bwps);
    auto gnbPhy = NrHelper::GetGnbPhy(gnbDev.Get(0), 0);
    gnbPhy->SetAttribute("Numerology", UintegerValue(1));
    gnbPhy->SetAttribute("TxPower", DoubleValue(37 + 5)); // transmit power plus antenna gain
    gnbPhy->SetAttribute("Pattern", StringValue("DL|DL|DL|S|UL|"));
    for (uint32_t i = 0; i < n; ++i)
    {
        auto phy = NrHelper::GetUePhy(ueDevs.Get(i), 0);
        // There is no interference, so extra loss and extra noise have the same effect.
        phy->SetAttribute("NoiseFigure", DoubleValue(9 + users[i].shadowDb));
        // Phone power plus the drone's antenna gain. The default of 2 dBm loses all feedback.
        phy->SetAttribute("TxPower", DoubleValue(23 + 5));
    }
    nr->AssignStreams({.gnbDevs = gnbDev, .ueDevs = ueDevs});

    auto [remoteHost, remoteAddress] = epc->SetupRemoteHost("100Gb/s", 2500, Seconds(0));
    InternetStackHelper internet;
    internet.Install(ues);
    auto addresses = epc->AssignUeIpv4Address(ueDevs);
    nr->AttachToClosestGnb(ueDevs, gnbDev);

    for (uint32_t i = 0; i < n; ++i)
    {
        PacketSinkHelper sink("ns3::UdpSocketFactory",
                              InetSocketAddress(Ipv4Address::GetAny(), PORT));
        sink.Install(ues.Get(i)).Get(0)->TraceConnectWithoutContext(
            "Rx",
            MakeBoundCallback(&Received, &users[i], takeOff));
        users[i].socket = Socket::CreateSocket(remoteHost, UdpSocketFactory::GetTypeId());
        users[i].socket->Connect(InetSocketAddress(addresses.GetAddress(i), PORT));
        Simulator::Schedule(takeOff + Seconds(users[i].arrival), &StartDownload, &users[i]);
    }

    if (traces)
    {
        nr->EnableTraces();
    }
    Simulator::Stop(landing);
    Simulator::Run();
    Simulator::Destroy();

    std::ofstream file(out);
    file << std::setprecision(10)
         << "user,size_bytes,arrival_s,finish_s,received_bytes,packets,packets_sent\n";
    for (uint32_t i = 0; i < n; ++i)
    {
        const auto& u = users[i];
        file << i << ',' << u.size << ',' << u.arrival << ',' << u.finish << ',' << u.received
             << ',' << u.hasChunk.size() << ',' << u.chunkOf.size() << '\n';
    }
    file.close();
    NS_ABORT_MSG_IF(!file, "cannot write " << out);
    return 0;
}
